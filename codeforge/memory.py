"""Memoria persistente y aprendizaje continuo (SQLite + embeddings).

  * episodes  : historial de tareas (objetivo, resultado, resumen, pasos)
  * lessons   : lecciones aprendidas por reflexión (qué funcionó / qué falló)
  * skills    : procedimientos reutilizables extraídos de tareas exitosas
  * tool_stats: fiabilidad de cada herramienta (éxitos, fallos, tiempo medio)
  * facts     : hechos clave/valor sobre el entorno y el usuario

Las lecciones y skills tienen una puntuación que sube cuando su uso coincide con
éxito y baja con fracaso, de modo que el agente prioriza lo que le funciona.
"""
from __future__ import annotations

import json
import math
import sqlite3
import threading
import time
from pathlib import Path
from typing import Callable

Embedder = Callable[[str], list[float]]

SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes(id INTEGER PRIMARY KEY, ts REAL, goal TEXT, status TEXT,
    summary TEXT, steps INTEGER, data TEXT);
CREATE TABLE IF NOT EXISTS lessons(id INTEGER PRIMARY KEY, ts REAL, text TEXT, tags TEXT,
    emb TEXT, score REAL DEFAULT 1.0, uses INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS skills(id INTEGER PRIMARY KEY, ts REAL, name TEXT UNIQUE, description TEXT,
    steps TEXT, emb TEXT, successes INTEGER DEFAULT 1, failures INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS tool_stats(tool TEXT PRIMARY KEY, ok INTEGER DEFAULT 0, fail INTEGER DEFAULT 0,
    total_time REAL DEFAULT 0, last_error TEXT);
CREATE TABLE IF NOT EXISTS facts(key TEXT PRIMARY KEY, value TEXT, ts REAL);
"""


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class Memory:
    def __init__(self, path: str | Path, embedder: Embedder):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.embed = embedder
        self._lock = threading.Lock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.db.commit()

    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur

    # ---------------------------------------------------------------- episodios
    def add_episode(self, goal: str, status: str, summary: str, steps: int, data: dict | None = None) -> int:
        cur = self._exec("INSERT INTO episodes(ts,goal,status,summary,steps,data) VALUES(?,?,?,?,?,?)",
                         (time.time(), goal, status, summary, steps, json.dumps(data or {}, ensure_ascii=False)))
        return int(cur.lastrowid)

    def recent_episodes(self, n: int = 5) -> list[dict]:
        rows = self._exec("SELECT goal,status,summary FROM episodes ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        return [{"goal": g, "status": s, "summary": m} for g, s, m in rows]

    # ---------------------------------------------------------------- lecciones
    def add_lesson(self, text: str, tags: list[str] | None = None) -> int:
        text = text.strip()
        if not text:
            return -1
        emb = self.embed(text)
        # deduplicación semántica: refuerza la lección existente si es casi igual
        for lid, _t, e, _s in self._iter("SELECT id,text,emb,score FROM lessons"):
            if cosine(emb, e) > 0.95:
                self._exec("UPDATE lessons SET score=score+0.5, ts=? WHERE id=?", (time.time(), lid))
                return lid
        cur = self._exec("INSERT INTO lessons(ts,text,tags,emb) VALUES(?,?,?,?)",
                         (time.time(), text, json.dumps(tags or []), json.dumps(emb)))
        return int(cur.lastrowid)

    def _iter(self, sql: str):
        for row in self._exec(sql).fetchall():
            row = list(row)
            row[2] = json.loads(row[2]) if row[2] else []
            yield row

    def search_lessons(self, query: str, k: int = 6) -> list[dict]:
        q = self.embed(query)
        scored = []
        for lid, text, emb, score in self._iter("SELECT id,text,emb,score FROM lessons"):
            sim = cosine(q, emb)
            scored.append((sim * (0.7 + 0.3 * math.tanh(score)), lid, text))
        scored.sort(reverse=True)
        out = [{"id": lid, "text": t, "relevance": round(s, 3)} for s, lid, t in scored[:k] if s > 0.05]
        for o in out:
            self._exec("UPDATE lessons SET uses=uses+1 WHERE id=?", (o["id"],))
        return out

    def reinforce_lessons(self, ids: list[int], success: bool) -> None:
        delta = 0.3 if success else -0.4
        for i in ids:
            self._exec("UPDATE lessons SET score=score+? WHERE id=?", (delta, i))
        self._exec("DELETE FROM lessons WHERE score < -2")  # olvido de lo que no sirve

    # ---------------------------------------------------------------- skills
    def save_skill(self, name: str, description: str, steps: list) -> None:
        emb = json.dumps(self.embed(name + " " + description))
        row = self._exec("SELECT id FROM skills WHERE name=?", (name,)).fetchone()
        if row:
            self._exec("UPDATE skills SET description=?, steps=?, emb=?, successes=successes+1, ts=? WHERE id=?",
                       (description, json.dumps(steps, ensure_ascii=False), emb, time.time(), row[0]))
        else:
            self._exec("INSERT INTO skills(ts,name,description,steps,emb) VALUES(?,?,?,?,?)",
                       (time.time(), name, description, json.dumps(steps, ensure_ascii=False), emb))

    def search_skills(self, query: str, k: int = 3) -> list[dict]:
        q = self.embed(query)
        res = []
        for sid, name, desc, steps, emb, ok, ko in self._exec(
                "SELECT id,name,description,steps,emb,successes,failures FROM skills").fetchall():
            sim = cosine(q, json.loads(emb))
            reliability = (ok + 1) / (ok + ko + 2)
            res.append((sim * reliability, name, desc, json.loads(steps)))
        res.sort(key=lambda r: r[0], reverse=True)
        return [{"name": n, "description": d, "steps": s} for sc, n, d, s in res[:k] if sc > 0.15]

    # ---------------------------------------------------------------- herramientas
    def record_tool(self, tool: str, ok: bool, dt: float, error: str = "") -> None:
        self._exec("INSERT OR IGNORE INTO tool_stats(tool) VALUES(?)", (tool,))
        if ok:
            self._exec("UPDATE tool_stats SET ok=ok+1,total_time=total_time+? WHERE tool=?", (dt, tool))
        else:
            self._exec("UPDATE tool_stats SET fail=fail+1,total_time=total_time+?,last_error=? WHERE tool=?",
                       (dt, error[:500], tool))

    def tool_stats(self) -> dict[str, dict]:
        rows = self._exec("SELECT tool,ok,fail,total_time,last_error FROM tool_stats").fetchall()
        return {t: {"ok": o, "fail": f, "avg_s": round(tt / max(o + f, 1), 2), "last_error": e}
                for t, o, f, tt, e in rows}

    # ---------------------------------------------------------------- hechos
    def set_fact(self, key: str, value: str) -> None:
        self._exec("INSERT OR REPLACE INTO facts(key,value,ts) VALUES(?,?,?)", (key, value, time.time()))

    def get_facts(self) -> dict[str, str]:
        return dict(self._exec("SELECT key,value FROM facts").fetchall())

    def close(self) -> None:
        self.db.close()
