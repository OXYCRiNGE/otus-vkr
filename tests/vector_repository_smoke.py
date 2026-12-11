"""Local real Qdrant, isolated disposable collection, synthetic registry scopes."""
from uuid import uuid4
from app.config import get_settings
from app.graph_models import VersionGraph, ChunkInput
from app.repositories.vector import VectorRepository, VectorUnavailable
from app.security.access_scope import AccessScope, AuthorizedVersion
from app.security.authorization import AuthorizationService
from app.security.identity import AuthenticatedIdentity


def main():
    settings=get_settings().model_copy(update={
        "qdrant_collection":"smoke_"+uuid4().hex,"embedding_dimension":3})
    project="reporthub"
    public,private,user_a,user_b=[uuid4() for _ in range(4)]
    a=AuthenticatedIdentity(issuer="fixture",subject="a")
    b=AuthenticatedIdentity(issuer="fixture",subject="b")
    class Registry:
        scopes={
            "a":AccessScope(user_a,project,("developer",),
                (AuthorizedVersion(public,1,0),AuthorizedVersion(private,2,0))),
            "b":AccessScope(user_b,project,("employee",),(AuthorizedVersion(public,1,0),))}
        def read_scope(self,identity,project_id):
            return self.scopes.get(identity.subject) if project_id==project else None
    registry=Registry()
    repo=VectorRepository(settings,AuthorizationService(registry))
    def batch(doc,version,roles,project_id=project):
        return VersionGraph(project_id=project_id,document_id=doc,version=version,
            acl_revision=0,allowed_roles=roles,
            chunks=(ChunkInput(ordinal=0,text="fixture",locator="p1"),))
    pub=batch(public,1,("developer","employee"))
    sec=batch(private,2,("developer",))
    pending=batch(public,2,("developer","employee"))
    crossed=batch(private,1,("developer","employee"))
    foreign=batch(public,1,("developer","employee"),"billing")
    try:
        repo.initialize()
        repo.initialize()
        try:
            VectorRepository(settings.model_copy(update={"embedding_dimension":4})).initialize()
        except VectorUnavailable:
            pass
        else:
            raise AssertionError("dimension mismatch accepted")
        for item in (pub,sec,pending,crossed,foreign,sec):
            repo.stage_version(item,{0:[1,0,0]})
        def ids(identity):
            return {str(h.chunk_id) for h in repo.search(identity,project,[1,0,0])}
        assert ids(a)=={pub.chunk_ref(0).key,sec.chunk_ref(0).key}
        assert ids(b)=={pub.chunk_ref(0).key}
        registry.scopes["a"]=AccessScope(user_a,project,("developer",),
            (AuthorizedVersion(public,1,0),AuthorizedVersion(private,2,1)))
        assert ids(a)=={pub.chunk_ref(0).key}
        registry.scopes["a"]=AccessScope(user_a,project,("developer",),
            (AuthorizedVersion(public,1,0),))
        repo.purge_version(project,private,2)
        assert repo._request("GET",repo.collection+"/points/"+sec.chunk_ref(0).key,
                             missing_ok=True) is None
        assert ids(a)=={pub.chunk_ref(0).key}
        print("VectorRepository smoke test PASSED")
    finally:
        # Only the unique fixture collection, never the configured collection.
        repo._request("DELETE",repo.collection,missing_ok=True)


if __name__=="__main__":
    main()
