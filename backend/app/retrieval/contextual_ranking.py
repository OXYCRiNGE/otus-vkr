"""Bounded serialization of authorized graph context for relevance scoring only."""
INSTRUCTION = ("Given a question about software engineering knowledge, rank passages "
    "that provide evidence needed to answer it, including causes, constraints, "
    "rationale and dependencies. Prefer actual supporting evidence over passages "
    "that merely repeat the question or describe a related implementation. "
    "Consider supplied graph relations as context, not as proof of an unstated claim.")


def display_ref(ref):
    # Avoid irrelevant opaque IDs; entity names originate in authorized graph reads.
    if ref.kind in ("Document","Chunk"):
        return ref.kind
    return ref.key


def contextual_passage(candidate, max_graph_bytes=384):
    """Generic enrichment of all candidates; no gold labels, IDs or score bonuses.

    Only existing authorized paths ending in the candidate's evidence are used.
    Prefer paths with more semantic hops and fewer structural hops. Preserve
    directions; render only actual triples. Never truncate the original chunk.
    """
    paths = []
    for path in candidate.paths:
        if not path or path[-1].source_chunk_id != candidate.chunk.chunk_id:
            continue
        semantic = [h for h in path if h.kind != "HAS_CHUNK"]
        if not semantic:
            continue
        triples = tuple(f"{display_ref(h.start)} -{h.kind}"
            + (f"/{h.interaction_type}" if h.interaction_type else "")
            + f"-> {display_ref(h.end)}" for h in semantic)
        paths.append((-len(semantic),len(path),triples))
    lines, seen = [],set()
    for _,_,triples in sorted(paths):
        new = [t for t in triples if t not in seen]
        if not new:
            continue
        trial = "\n".join(["Graph context:",*lines,*new])
        if len(trial.encode("utf-8")) > max_graph_bytes:
            continue
        lines.extend(new)
        seen.update(new)
    return ("\n".join(["Graph context:",*lines,"Passage:",candidate.chunk.text])
            if lines else candidate.chunk.text)
