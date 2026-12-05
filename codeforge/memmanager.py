"""Gestor de memoria: conversación persistente dentro del límite de tokens del modelo.

* Conversaciones y mensajes se guardan en SQLite (sobreviven a reinicios).
* Antes de cada llamada se construye un contexto que cabe en ``n_ctx``:
    sistema + conocimiento del grafo + resumen acumulado + últimos turnos completos.
  Cuando los turnos antiguos dejan de caber se resumen (de forma incremental) y el resumen
  se guarda; los mensajes originales siguen en la base de datos.
* Los textos demasiado grandes (un mensaje enorme, un documento, una memoria muy larga) se
  fraccionan en trozos que caben en el contexto y se procesan por partes (map-reduce):
  cada trozo se resume/analiza por separado y luego se combinan los resultados, en varios
  niveles si hace falta.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY, title TEXT, created REAL, updated REAL,
    summary TEXT DEFAULT '', summarized_upto INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, conv INTEGER NOT NULL, role TEXT, content TEXT,
    ts REAL, tokens INTEGER DEFAULT 0, meta TEXT DEFAULT '{}');
CREATE INDEX IF NOT EXISTS messages_conv ON messages(conv, id);
"""

CHARS_PER_TOKEN = 3.2  # estimación conservadora para español/código con tokenizadores BPE


def estimate_tokens(text: str) -> int:
    return int(len(text or "") / CHARS_PER_TOKEN) + 1


def chunk_text(text: str, max_tokens: int, overlap_tokens: int = 0) -> list[str]:
    """Divide un texto en trozos de ~``max_tokens`` respetando párrafos, líneas y frases."""
    limit = max(200, int(max_tokens * CHARS_PER_TOKEN))
    overlap = int(overlap_tokens * CHARS_PER_TOKEN)
    if len(text) <= limit:
        return [text]
    pieces: list[str] = []
    for para in re.split(r"(\n\s*\n)", text):
        if len(para) <= limit:
            pieces.append(para)
            continue
        for line in para.splitlines(keepends=True):
            if len(line) <= limit:
                pieces.append(line)
                continue
            for sent in re.split(r"(?<=[.!?;])\s+", line):
                while len(sent) > limit:  # frase gigantesca (p. ej. JSON minificado): corte duro
                    pieces.append(sent[:limit])
                    sent = sent[limit:]
                pieces.append(sent + " ")
    chunks, cur = [], ""
    for p in pieces:
        if len(cur) + len(p) > limit and cur.strip():
            chunks.append(cur)
            cur = cur[-overlap:] if overlap else ""
        cur += p
    if cur.strip():
        chunks.append(cur)
    return chunks


class MemoryManager:
    def __init__(self, path: str | Path, llm, cfg: dict | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.llm = llm
        self.cfg = cfg or {}
        self._lock = threading.RLock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.db.commit()

    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur

    # ------------------------------------------------------------ presupuesto de tokens
    @property
    def n_ctx(self) -> int:
        return int(self.cfg.get("context_tokens") or self.cfg.get("n_ctx") or 8192)

    @property
    def reply_tokens(self) -> int:
        return int(self.cfg.get("reply_tokens") or 1024)

    def budget(self) -> int:
        """Tokens disponibles para la entrada (contexto menos respuesta y margen de seguridad)."""
        return max(512, int((self.n_ctx - self.reply_tokens) * 0.92) - 64)

    def count(self, text: str) -> int:
        fn = getattr(self.llm, "count_tokens", None)
        if fn and len(text) > 4000:  # cuenta exacta solo cuando importa
            try:
                return int(fn(text))
            except Exception:  # noqa: BLE001
                pass
        return estimate_tokens(text)

    def count_messages(self, msgs: list[dict]) -> int:
        return sum(self.count(m["content"] if isinstance(m["content"], str) else json.dumps(m["content"])) + 4
                   for m in msgs)

    # ------------------------------------------------------------ conversaciones
    def new_conversation(self, title: str = "Nueva conversación") -> int:
        now = time.time()
        return int(self._exec("INSERT INTO conversations(title,created,updated) VALUES(?,?,?)",
                              (title[:120], now, now)).lastrowid)

    def conversations(self) -> list[dict]:
        rows = self._exec("SELECT c.id,c.title,c.updated,(SELECT COUNT(*) FROM messages m WHERE m.conv=c.id),"
                          "length(c.summary) FROM conversations c ORDER BY c.updated DESC").fetchall()
        return [{"id": r[0], "title": r[1], "updated": r[2], "messages": r[3], "summarized": bool(r[4])} for r in rows]

    def rename(self, conv: int, title: str) -> None:
        self._exec("UPDATE conversations SET title=? WHERE id=?", (title[:120], conv))

    def delete(self, conv: int) -> None:
        self._exec("DELETE FROM messages WHERE conv=?", (conv,))
        self._exec("DELETE FROM conversations WHERE id=?", (conv,))

    def add(self, conv: int, role: str, content: str, meta: dict | None = None) -> int:
        mid = int(self._exec("INSERT INTO messages(conv,role,content,ts,tokens,meta) VALUES(?,?,?,?,?,?)",
                             (conv, role, content, time.time(), estimate_tokens(content),
                              json.dumps(meta or {}, ensure_ascii=False))).lastrowid)
        self._exec("UPDATE conversations SET updated=? WHERE id=?", (time.time(), conv))
        return mid

    def messages(self, conv: int, after: int = 0) -> list[dict]:
        rows = self._exec("SELECT id,role,content,ts,tokens,meta FROM messages WHERE conv=? AND id>? ORDER BY id",
                          (conv, after)).fetchall()
        return [{"id": r[0], "role": r[1], "content": r[2], "ts": r[3], "tokens": r[4], "meta": json.loads(r[5] or "{}")}
                for r in rows]

    def info(self, conv: int) -> dict:
        r = self._exec("SELECT id,title,summary,summarized_upto FROM conversations WHERE id=?", (conv,)).fetchone()
        if not r:
            raise KeyError(f"no existe la conversación {conv}")
        total = self._exec("SELECT COALESCE(SUM(tokens),0), COUNT(*) FROM messages WHERE conv=?", (conv,)).fetchone()
        return {"id": r[0], "title": r[1], "summary": r[2], "summarized_upto": r[3],
                "stored_tokens": total[0], "stored_messages": total[1], "budget": self.budget(), "n_ctx": self.n_ctx}

    # ------------------------------------------------------------ contexto que cabe
    def build_context(self, conv: int, system: str, knowledge: str = "", user_extra: str = "") -> tuple[list[dict], dict]:
        """Devuelve los mensajes a enviar y un informe de uso. Resume lo antiguo si no cabe."""
        info = self.info(conv)
        budget = self.budget()
        knowledge = self.fit_text(knowledge, int(budget * 0.25)) if knowledge else ""
        sys_txt = system + (f"\n\nMemoria relevante (grafo de conocimiento):\n{knowledge}" if knowledge else "")
        recent = self.messages(conv, info["summarized_upto"])
        summary = info["summary"]

        def assemble() -> list[dict]:
            msgs = [{"role": "system", "content": sys_txt + (
                f"\n\nResumen de la conversación anterior:\n{summary}" if summary else "")}]
            msgs += [{"role": m["role"], "content": m["content"]} for m in recent if m["role"] in ("user", "assistant")]
            if user_extra:
                msgs[-1]["content"] += "\n\n" + user_extra
            return msgs

        msgs = assemble()
        compacted = False
        # 1) mientras no quepa, pasar los turnos más antiguos al resumen (dejando al menos el último)
        while self.count_messages(msgs) > budget and len(recent) > 1:
            cut = max(1, len(recent) // 2)
            old, recent = recent[:cut], recent[cut:]
            summary = self._summarize_turns(summary, old, int(budget * 0.2))
            self._exec("UPDATE conversations SET summary=?, summarized_upto=? WHERE id=?",
                       (summary, old[-1]["id"], conv))
            compacted = True
            msgs = assemble()
        # 2) si el último mensaje por sí solo es enorme, se recorta (el chat ya lo habrá troceado antes)
        if self.count_messages(msgs) > budget:
            rest = budget - self.count_messages(msgs[:-1]) - 16
            msgs[-1]["content"] = self.fit_text(msgs[-1]["content"], max(rest, 200))
        used = self.count_messages(msgs)
        return msgs, {"used_tokens": used, "budget": budget, "n_ctx": self.n_ctx, "compacted": compacted,
                      "summary_tokens": estimate_tokens(summary), "recent_messages": len(recent)}

    def fit_text(self, text: str, max_tokens: int) -> str:
        """Recorta un texto a ``max_tokens`` conservando principio y final."""
        if self.count(text) <= max_tokens:
            return text
        keep = int(max_tokens * CHARS_PER_TOKEN)
        return text[: keep * 2 // 3] + "\n…[recortado para caber en el contexto]…\n" + text[-keep // 3:]

    def _summarize_turns(self, summary: str, turns: list[dict], max_tokens: int) -> str:
        convo = "\n".join(f"{'Usuario' if t['role'] == 'user' else 'Asistente'}: {t['content']}" for t in turns)
        text = (f"Resumen previo:\n{summary}\n\n" if summary else "") + f"Nuevos turnos:\n{convo}"
        out = self.map_reduce(text, "Actualiza el resumen de la conversación. Conserva datos concretos, decisiones, "
                                    "preferencias del usuario, nombres, cifras y tareas pendientes. Sé conciso.",
                              max_out_tokens=max(150, max_tokens))
        return self.fit_text(out, max_tokens)

    # ------------------------------------------------------------ textos grandes
    def chunks(self, text: str, share: float = 0.45) -> list[str]:
        return chunk_text(text, int(self.budget() * share), overlap_tokens=40)

    def map_reduce(self, text: str, instruction: str, max_out_tokens: int = 600, depth: int = 0) -> str:
        """Aplica ``instruction`` a un texto de cualquier tamaño: lo trocea, procesa cada trozo
        y combina los resultados (recursivamente si la combinación tampoco cabe)."""
        parts = self.chunks(text)
        if len(parts) == 1:
            return self._ask(instruction, text, max_out_tokens)
        partial = [self._ask(instruction + f"\n(Fragmento {i + 1} de {len(parts)}.)", p, max_out_tokens)
                   for i, p in enumerate(parts)]
        joined = "\n\n".join(f"[Parte {i + 1}]\n{p}" for i, p in enumerate(partial))
        if depth >= 4:
            return self.fit_text(joined, max_out_tokens * 2)
        return self.map_reduce(joined, instruction + " Combina las partes en un único resultado coherente.",
                               max_out_tokens, depth + 1)

    def _ask(self, instruction: str, text: str, max_tokens: int) -> str:
        msgs = [{"role": "system", "content": "Procesas textos con precisión. Responde en español."},
                {"role": "user", "content": f"{instruction}\n\n---\n{text}"}]
        try:
            return self.llm.chat(msgs, max_tokens=max_tokens, temperature=0.1).strip()
        except Exception as e:  # noqa: BLE001 - nunca perder el contenido por un fallo del modelo
            return self.fit_text(text, max_tokens) + f"\n[sin resumir: {e}]"

    def close(self) -> None:
        self.db.close()

