"""Read-only factorial diagnostic; never changes production ranking."""
from time import perf_counter
from app.retrieval.rerank_probe import load_fixture, QUESTIONS, PROJECT
from app.models.transport import ModelError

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


def main():
    identity, service, models, result, names, expected = load_fixture()
    candidates = result.candidates
    plain = [c.chunk.text for c in candidates]
    enriched = [contextual_passage(c) for c in candidates]
    question = QUESTIONS[0][1]
    print("Candidates:",len(plain),"enriched:",sum(a!=b for a,b in zip(plain,enriched)))
    print("Model:",models.reranker.transport.model)
    cases = (("baseline",plain,None),("A_instruction",plain,INSTRUCTION),
             ("B_graph_context",enriched,None),("AB_combined",enriched,INSTRUCTION))
    summary, scores = [],{}
    for name,texts,instruction in cases:
        service.recheck(identity,PROJECT,result.scope)
        start=perf_counter()
        try:
            ranked=models.reranker.rerank(question,texts,len(texts),instruction=instruction)
        except ModelError as exc:
            print(name,"FAILED:",type(exc).__name__,flush=True)
            continue
        elapsed=perf_counter()-start
        service.recheck(identity,PROJECT,result.scope)
        if len(ranked)!=len(texts) or {r.index for r in ranked}!=set(range(len(texts))):
            raise RuntimeError("Incomplete ranking")
        scores[name]={r.index:r.score for r in ranked}
        positions=[]
        print("\n===",name,"===")
        for position,row in enumerate(ranked,1):
            c=candidates[row.index]
            mark="EXPECTED" if row.index in expected else ""
            if mark:
                positions.append(position)
            print(f"{position:02d} | {row.score:.8f} | "
                  f"{names[(c.chunk.document_id,c.chunk.version)]} | {c.chunk.locator} | {mark}")
            if position<=5 or mark:
                print("    "+texts[row.index].replace("\n"," "))
        summary.append((name,positions,elapsed))
    service.recheck(identity,PROJECT,result.scope)
    print("\n=== SUMMARY ===")
    for name,positions,elapsed in summary:
        print(name,"expected ranks:",positions,"top5:",min(positions)<=5,
              "top10:",min(positions)<=10,"seconds:",round(elapsed,3))
    for base,changed in (("baseline","A_instruction"),("B_graph_context","AB_combined")):
        if base in scores and changed in scores:
            diff=max(abs(scores[base][i]-scores[changed][i]) for i in scores[base])
            print("Instruction score change:",base,"->",changed,"max_abs_diff:",diff)
            if diff<=1e-7:
                print("WARNING: instruction effect not observed; check API/template forwarding")
    print("Diagnostic complete (read-only; unchanged production policy)")
    if len(summary)!=len(cases):
        raise SystemExit(1)


if __name__=="__main__":
    main()
