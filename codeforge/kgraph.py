"""Memoria en grafo de conocimiento (SQLite + embeddings).

Nodos  : conceptos, hechos, personas, proyectos, lecciones, documentos y fragmentos.
Aristas: relaciones dirigidas con nombre ("usa", "es_un", "depende_de", "parte_de"…).

El agente y el chat consultan el grafo por similitud semántica y amplían el resultado con
los vecinos de cada nodo, de modo que el contexto incluye también lo relacionado.
Todo se puede gestionar a mano desde la WebUI (Configuración → Memoria en grafo).
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Callable, Iterable

from codeforge.memory import cosine

Embedder = Callable[[str], list[float]]

SCHEMA = """
CREATE TABLE IF NOT EXISTS kg_nodes(id INTEGER PRIMARY KEY, label TEXT NOT NULL, type TEXT DEFAULT 'concepto',
    content TEXT DEFAULT '', emb TEXT, weight REAL DEFAULT 1.0, uses INTEGER DEFAULT 0,
    source TEXT DEFAULT 'manual', created REAL, updated REAL);
CREATE UNIQUE INDEX IF NOT EXISTS kg_nodes_label ON kg_nodes(lower(label), type);
CREATE TABLE IF NOT EXISTS kg_edges(id INTEGER PRIMARY KEY, src INTEGER NOT NULL, dst INTEGER NOT NULL,
    relation TEXT NOT NULL, weight REAL DEFAULT 1.0, created REAL,
    UNIQUE(src, dst, relation));
CREATE INDEX IF NOT EXISTS kg_edges_src ON kg_edges(src);
CREATE INDEX IF NOT EXISTS kg_edges_dst ON kg_edges(dst);
"""

NODE_TYPES = ["concepto", "hecho", "persona", "proyecto", "herramienta", "lección", "preferencia",
              "documento", "fragmento", "tarea", "resumen"]


def _norm_rel(rel: str) -> str:
    rel = re.sub(r"\s+", "_", (rel or "").strip().lower())
    return rel[:60] or "relacionado_con"


class KnowledgeGraph:
    def __init__(self, path: str | Path, embedder: Embedder):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.embed = embedder
        self._lock = threading.RLock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        self.db.commit()
        self._emb_cache: dict[int, list[float]] | None = None

    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur

    def _row(self, r) -> dict:
        return {"id": r[0], "label": r[1], "type": r[2], "content": r[3], "weight": round(r[4], 3),
                "uses": r[5], "source": r[6], "created": r[7], "updated": r[8]}

    _COLS = "id,label,type,content,weight,uses,source,created,updated"

    # ------------------------------------------------------------ nodos
    def add_node(self, label: str, type: str = "concepto", content: str = "", source: str = "manual",
                 weight: float = 1.0) -> int:
        """Crea el nodo o, si ya existe uno con la misma etiqueta y tipo, lo refuerza y completa."""
        label = (label or "").strip()[:200]
        if not label:
            raise ValueError("el nodo necesita una etiqueta")
        type = (type or "concepto").strip().lower()[:40]
        now = time.time()
        row = self._exec("SELECT id, content FROM kg_nodes WHERE lower(label)=lower(?) AND type=?",
                         (label, type)).fetchone()
        if row:
            nid, old = row
            new = old if not content or content in old else (old + "\n" + content).strip()[-8000:]
            emb = json.dumps(self.embed(f"{label}. {new}"))
            self._exec("UPDATE kg_nodes SET content=?, emb=?, weight=weight+0.2, updated=? WHERE id=?",
                       (new, emb, now, nid))
        else:
            emb = json.dumps(self.embed(f"{label}. {content}"))
            nid = int(self._exec("INSERT INTO kg_nodes(label,type,content,emb,weight,source,created,updated) "
                                 "VALUES(?,?,?,?,?,?,?,?)",
                                 (label, type, content[:8000], emb, weight, source, now, now)).lastrowid)
        self._emb_cache = None
        return nid

    def update_node(self, nid: int, **fields) -> dict:
        cur = self.get_node(nid)
        if not cur:
            raise KeyError(f"no existe el nodo {nid}")
        label = str(fields.get("label", cur["label"])).strip()[:200] or cur["label"]
        type = str(fields.get("type", cur["type"])).strip().lower()[:40] or cur["type"]
        content = str(fields.get("content", cur["content"]))[:8000]
        weight = float(fields.get("weight", cur["weight"]))
        emb = json.dumps(self.embed(f"{label}. {content}"))
        self._exec("UPDATE kg_nodes SET label=?, type=?, content=?, weight=?, emb=?, updated=? WHERE id=?",
                   (label, type, content, weight, emb, time.time(), nid))
        self._emb_cache = None
        return self.get_node(nid)

    def delete_node(self, nid: int) -> None:
        self._exec("DELETE FROM kg_edges WHERE src=? OR dst=?", (nid, nid))
        self._exec("DELETE FROM kg_nodes WHERE id=?", (nid,))
        self._emb_cache = None

    def get_node(self, nid: int) -> dict | None:
        r = self._exec(f"SELECT {self._COLS} FROM kg_nodes WHERE id=?", (nid,)).fetchone()
        return self._row(r) if r else None

    def find_node(self, label: str) -> dict | None:
        r = self._exec(f"SELECT {self._COLS} FROM kg_nodes WHERE lower(label)=lower(?) ORDER BY weight DESC",
                       (label.strip(),)).fetchone()
        return self._row(r) if r else None

    def merge_nodes(self, keep: int, remove: int) -> dict:
        """Fusiona ``remove`` en ``keep``: contenido, peso y aristas pasan al que se conserva."""
        a, b = self.get_node(keep), self.get_node(remove)
        if not a or not b or keep == remove:
            raise ValueError("nodos no válidos para fusionar")
        content = a["content"] if b["content"] in a["content"] else (a["content"] + "\n" + b["content"]).strip()
        with self._lock:
            for src, dst, rel, w in self.db.execute(
                    "SELECT src,dst,relation,weight FROM kg_edges WHERE src=? OR dst=?", (remove, remove)).fetchall():
                s2, d2 = (keep if src == remove else src), (keep if dst == remove else dst)
                if s2 != d2:
                    self.db.execute("INSERT OR IGNORE INTO kg_edges(src,dst,relation,weight,created) VALUES(?,?,?,?,?)",
                                    (s2, d2, rel, w, time.time()))
            self.db.execute("DELETE FROM kg_edges WHERE src=? OR dst=?", (remove, remove))
            self.db.execute("DELETE FROM kg_nodes WHERE id=?", (remove,))
            self.db.commit()
        return self.update_node(keep, content=content, weight=a["weight"] + b["weight"])

    # ------------------------------------------------------------ aristas
    def add_edge(self, src: int | str, dst: int | str, relation: str = "relacionado_con", weight: float = 1.0) -> int:
        s, d = self._resolve(src), self._resolve(dst)
        if s == d:
            raise ValueError("una arista necesita dos nodos distintos")
        rel = _norm_rel(relation)
        row = self._exec("SELECT id FROM kg_edges WHERE src=? AND dst=? AND relation=?", (s, d, rel)).fetchone()
        if row:
            self._exec("UPDATE kg_edges SET weight=weight+0.2 WHERE id=?", (row[0],))
            return row[0]
        return int(self._exec("INSERT INTO kg_edges(src,dst,relation,weight,created) VALUES(?,?,?,?,?)",
                              (s, d, rel, weight, time.time())).lastrowid)

    def delete_edge(self, eid: int) -> None:
        self._exec("DELETE FROM kg_edges WHERE id=?", (eid,))

    def _resolve(self, ref: int | str) -> int:
        if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
            if not self.get_node(int(ref)):
                raise KeyError(f"no existe el nodo {ref}")
            return int(ref)
        n = self.find_node(str(ref))
        return n["id"] if n else self.add_node(str(ref))

    def edges_of(self, nid: int) -> list[dict]:
        rows = self._exec("SELECT e.id,e.src,e.dst,e.relation,e.weight,a.label,b.label FROM kg_edges e "
                          "JOIN kg_nodes a ON a.id=e.src JOIN kg_nodes b ON b.id=e.dst WHERE e.src=? OR e.dst=?",
                          (nid, nid)).fetchall()
        return [{"id": r[0], "src": r[1], "dst": r[2], "relation": r[3], "weight": round(r[4], 3),
                 "src_label": r[5], "dst_label": r[6]} for r in rows]

    # ------------------------------------------------------------ consulta
    def _embeddings(self) -> dict[int, list[float]]:
        if self._emb_cache is None:
            self._emb_cache = {i: json.loads(e) for i, e in self._exec("SELECT id, emb FROM kg_nodes").fetchall() if e}
        return self._emb_cache

    def search(self, query: str, k: int = 8, types: Iterable[str] | None = None) -> list[dict]:
        """Búsqueda híbrida: similitud de embeddings + coincidencia de palabras + peso del nodo."""
        q = self.embed(query)
        words = {w for w in re.findall(r"\w{3,}", query.lower())}
        allowed = set(types or [])
        scored = []
        for r in self._exec(f"SELECT {self._COLS} FROM kg_nodes").fetchall():
            n = self._row(r)
            if allowed and n["type"] not in allowed:
                continue
            sim = cosine(q, self._embeddings().get(n["id"], []))
            text = (n["label"] + " " + n["content"]).lower()
            lex = sum(1 for w in words if w in text) / max(len(words), 1)
            score = (0.65 * sim + 0.35 * lex) * (0.8 + 0.2 * math.tanh(n["weight"]))
            if score > 0.08:
                scored.append((score, n))
        scored.sort(key=lambda x: x[0], reverse=True)
        out = []
        for s, n in scored[:k]:
            n["score"] = round(s, 3)
            out.append(n)
        return out

    def neighbors(self, nid: int, depth: int = 1, limit: int = 30) -> dict:
        seen, frontier, edges = {nid}, [nid], {}
        for _ in range(max(1, depth)):
            nxt = []
            for x in frontier:
                for e in self.edges_of(x):
                    edges[e["id"]] = e
                    for y in (e["src"], e["dst"]):
                        if y not in seen and len(seen) < limit:
                            seen.add(y)
                            nxt.append(y)
            frontier = nxt
        nodes = [self.get_node(i) for i in seen]
        return {"nodes": [n for n in nodes if n], "edges": [e for e in edges.values() if e["src"] in seen and e["dst"] in seen]}

    def context_for(self, query: str, k: int = 6, max_chars: int = 2500) -> str:
        """Bloque de texto para el prompt: nodos relevantes y sus relaciones directas."""
        hits = self.search(query, k)
        if not hits:
            return ""
        lines, used = [], 0
        for n in hits:
            self._exec("UPDATE kg_nodes SET uses=uses+1 WHERE id=?", (n["id"],))
            rels = []
            for e in self.edges_of(n["id"])[:6]:
                rels.append(f"{e['src_label']} —{e['relation']}→ {e['dst_label']}")
            body = n["content"][:500].replace("\n", " ")
            line = f"- [{n['type']}] {n['label']}" + (f": {body}" if body else "") + (
                f"\n    relaciones: {'; '.join(rels)}" if rels else "")
            if used + len(line) > max_chars:
                break
            lines.append(line)
            used += len(line)
        return "\n".join(lines)

    # ------------------------------------------------------------ vista completa / import / export
    def snapshot(self, query: str = "", limit: int = 400) -> dict:
        if query:
            ids = {n["id"] for n in self.search(query, 40)}
            for i in list(ids):
                ids |= {n["id"] for n in self.neighbors(i, 1, 60)["nodes"]}
            rows = [self._exec(f"SELECT {self._COLS} FROM kg_nodes WHERE id=?", (i,)).fetchone() for i in ids]
        else:
            rows = self._exec(f"SELECT {self._COLS} FROM kg_nodes ORDER BY weight DESC, updated DESC LIMIT ?",
                              (limit,)).fetchall()
        nodes = [self._row(r) for r in rows if r]
        ids = {n["id"] for n in nodes}
        edges = [e for e in self.all_edges() if e["src"] in ids and e["dst"] in ids]
        return {"nodes": nodes, "edges": edges, "stats": self.stats(), "types": NODE_TYPES}

    def all_edges(self) -> list[dict]:
        rows = self._exec("SELECT id,src,dst,relation,weight FROM kg_edges").fetchall()
        return [{"id": r[0], "src": r[1], "dst": r[2], "relation": r[3], "weight": round(r[4], 3)} for r in rows]

    def stats(self) -> dict:
        n = self._exec("SELECT COUNT(*) FROM kg_nodes").fetchone()[0]
        e = self._exec("SELECT COUNT(*) FROM kg_edges").fetchone()[0]
        by_type = dict(self._exec("SELECT type, COUNT(*) FROM kg_nodes GROUP BY type").fetchall())
        return {"nodes": n, "edges": e, "by_type": by_type}

    def export(self) -> dict:
        rows = self._exec(f"SELECT {self._COLS} FROM kg_nodes").fetchall()
        return {"format": "codeforge-kg/1", "nodes": [self._row(r) for r in rows], "edges": self.all_edges()}

    def import_data(self, data: dict) -> dict:
        idmap, added = {}, 0
        for n in data.get("nodes", []):
            idmap[n.get("id")] = self.add_node(n["label"], n.get("type", "concepto"), n.get("content", ""),
                                               n.get("source", "importado"), float(n.get("weight", 1.0)))
            added += 1
        edges = 0
        for e in data.get("edges", []):
            s, d = idmap.get(e.get("src")), idmap.get(e.get("dst"))
            if s and d and s != d:
                self.add_edge(s, d, e.get("relation", "relacionado_con"), float(e.get("weight", 1.0)))
                edges += 1
        return {"nodes": added, "edges": edges}

    def reembed(self) -> int:
        """Recalcula los embeddings de todos los nodos (tras cambiar de modelo de embeddings)."""
        rows = self._exec("SELECT id, label, content FROM kg_nodes").fetchall()
        for i, label, content in rows:
            self._exec("UPDATE kg_nodes SET emb=? WHERE id=?", (json.dumps(self.embed(f"{label}. {content}")), i))
        self._emb_cache = None
        return len(rows)

    def clear(self) -> None:
        self._exec("DELETE FROM kg_edges")
        self._exec("DELETE FROM kg_nodes")
        self._emb_cache = None

    def prune(self, min_weight: float = 0.3) -> int:
        """Olvida nodos débiles sin relaciones ni usos (mantenimiento)."""
        rows = self._exec("SELECT id FROM kg_nodes WHERE weight < ? AND uses = 0 AND id NOT IN "
                          "(SELECT src FROM kg_edges UNION SELECT dst FROM kg_edges)", (min_weight,)).fetchall()
        for (i,) in rows:
            self.delete_node(i)
        return len(rows)

    # ------------------------------------------------------------ aprendizaje
    def learn_triples(self, triples: list[dict], source: str = "chat") -> dict:
        """Inserta tripletas {sujeto, relacion, objeto, tipo_sujeto?, tipo_objeto?, detalle?}."""
        nodes = edges = 0
        for t in triples:
            s, o = str(t.get("sujeto", "")).strip(), str(t.get("objeto", "")).strip()
            if not s:
                continue
            sid = self.add_node(s, t.get("tipo_sujeto") or "concepto", str(t.get("detalle", "")), source)
            nodes += 1
            if o:
                oid = self.add_node(o, t.get("tipo_objeto") or "concepto", "", source)
                nodes += 1
                if oid != sid:
                    self.add_edge(sid, oid, t.get("relacion") or "relacionado_con")
                    edges += 1
        return {"nodes": nodes, "edges": edges}

    def import_memory(self, memory) -> dict:
        """Lleva al grafo las lecciones, procedimientos y hechos de la memoria clásica."""
        n = 0
        for (text,) in memory._exec("SELECT text FROM lessons ORDER BY score DESC LIMIT 300").fetchall():
            self.add_node(text[:80], "lección", text, "memoria")
            n += 1
        for name, desc in memory._exec("SELECT name, description FROM skills").fetchall():
            self.add_node(name, "herramienta", desc, "memoria")
            n += 1
        for k, v in memory.get_facts().items():
            self.add_node(k, "hecho", v, "memoria")
            n += 1
        return {"nodes": n}

    def close(self) -> None:
        self.db.close()
