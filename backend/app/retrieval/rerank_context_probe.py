"""Read-only factorial diagnostic; never changes production ranking."""
from time import perf_counter
from app.retrieval.rerank_probe import load_fixture, QUESTIONS, PROJECT
from app.models.transport import ModelError

from app.retrieval.contextual_ranking import INSTRUCTION, contextual_passage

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
