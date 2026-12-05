"""Motor de grafo de estados (estilo LangGraph, sin dependencias).

Cada nodo es una función ``fn(state) -> dict | None`` que devuelve actualizaciones
parciales del estado. Las aristas pueden ser fijas o condicionales (una función
router que devuelve el nombre del siguiente nodo). Tras cada paso se guarda un
checkpoint JSON, lo que permite reanudar una tarea interrumpida.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

END = "__end__"
NodeFn = Callable[[dict], "dict | None"]
Router = Callable[[dict], str]


@dataclass
class StateGraph:
    nodes: dict[str, NodeFn] = field(default_factory=dict)
    edges: dict[str, str] = field(default_factory=dict)
    routers: dict[str, Router] = field(default_factory=dict)
    entry: str | None = None
    listeners: list[Callable[[str, dict, dict], None]] = field(default_factory=list)

    def add_node(self, name: str, fn: NodeFn) -> "StateGraph":
        self.nodes[name] = fn
        self.entry = self.entry or name
        return self

    def add_edge(self, src: str, dst: str) -> "StateGraph":
        self.edges[src] = dst
        return self

    def add_conditional_edges(self, src: str, router: Router) -> "StateGraph":
        self.routers[src] = router
        return self

    def set_entry(self, name: str) -> "StateGraph":
        self.entry = name
        return self

    def on_step(self, fn: Callable[[str, dict, dict], None]) -> None:
        self.listeners.append(fn)

    def next_node(self, current: str, state: dict) -> str:
        if current in self.routers:
            return self.routers[current](state)
        return self.edges.get(current, END)

    def validate(self) -> None:
        for src, dst in self.edges.items():
            if src not in self.nodes or (dst != END and dst not in self.nodes):
                raise ValueError(f"Arista inválida {src} -> {dst}")
        if self.entry not in self.nodes:
            raise ValueError("Nodo de entrada no definido")

    def run(self, state: dict, *, max_transitions: int = 500,
            checkpoint: Path | None = None, start: str | None = None) -> dict:
        self.validate()
        node = start or state.get("_node") or self.entry
        transitions = 0
        while node != END:
            if transitions >= max_transitions:
                state["status"] = "aborted"
                state.setdefault("errors", []).append("Límite de transiciones del grafo alcanzado")
                break
            fn = self.nodes[node]
            t0 = time.time()
            update = fn(state) or {}
            state.update(update)
            state.setdefault("trace", []).append(
                {"node": node, "t": round(time.time() - t0, 3), "keys": sorted(update.keys())}
            )
            for cb in self.listeners:
                cb(node, update, state)
            node = self.next_node(node, state)
            state["_node"] = node
            transitions += 1
            if checkpoint:
                save_checkpoint(checkpoint, state)
        return state


def _jsonable(obj: Any) -> Any:
    try:
        json.dumps(obj)
        return obj
    except TypeError:
        if isinstance(obj, dict):
            return {k: _jsonable(v) for k, v in obj.items() if not str(k).startswith("__")}
        if isinstance(obj, (list, tuple)):
            return [_jsonable(v) for v in obj]
        return repr(obj)


def save_checkpoint(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(_jsonable(state), ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def load_checkpoint(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
