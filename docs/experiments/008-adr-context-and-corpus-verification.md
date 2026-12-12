# ADR context and post-publication verification

Operator confirmed the initial architecture publication and preceding tests were successful; exact output was not supplied. Verify actual published corpus through developer and employee registry identities at the trusted post-JWT boundary (not a Keycloak login test). The existing storage ACL integration remains useful for isolated negative cases.

ADR explanations often omit their own identifier within the paragraph. For known registered ADRs, require exact external ID, filename and matching first textual title. The builder prefixes chunks with separately recorded trusted document metadata, preserves original chunk quotes, and proposes EXPLAINS for substantive text/table chunks. A focused judge checks actual rationale, problem, constraint or tradeoff rather than mere ID presence. Unknown/mismatched title and ambiguous inventory do not get this contextual enhancement. The same model is used; semantic correctness and recall require review. No actual document has been reindexed by this commit. Initial indexing only.

From infra:

    python -m unittest discover -s ../tests -p test_ingestion_batch.py -v
    python -m unittest discover -s ../tests -p test_fact_judge.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.ingestion.verify_demo
    docker compose -f compose.yaml exec backend python -m app.ingestion.adr_smoke

The first verification expects architecture.png active. ADR preview expects ADR-017 and ADR-019 still pending. Neither script publishes. Review actual explanations before publishing ADR-017; then use verify_demo --require-adr. All new tests pending. This does not certify full corpus quality, full lifecycle or end-to-end GraphRAG authorization.

## Observed results

Operator confirmed tests passed. ADR-017: 11 chunks, one EXPLAINS pointing to the 95-second duration versus 30-second HTTP timeout rationale (page 1, block 4). ADR-019: 8 chunks, 4 facts, one contextual EXPLAINS in the consequences section; this is a questionable semantic classification (implementation consequence rather than rationale). A conservative policy now skips automatic contextual EXPLAINS proposals for explicitly labeled consequences/outcomes sections, retaining all original text. This can omit legitimate rationale from those sections. New policy not yet live-tested.
