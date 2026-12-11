import unittest
from uuid import uuid4
import httpx
from app.config import Settings
from app.repositories.vector import VectorRepository, VectorUnavailable, access_filter, checked_vector
from app.security.access_scope import AccessScope, AuthorizedVersion
from app.security.authorization import AuthorizationService, AccessDenied
from app.security.identity import AuthenticatedIdentity


class Registry:
    def __init__(self,scope):
        self.scope=scope
    def read_scope(self,identity,project):
        return self.scope


class VectorTest(unittest.TestCase):
    def setUp(self):
        self.doc,self.other,self.chunk=uuid4(),uuid4(),uuid4()
        self.scope=AccessScope(uuid4(),"reporthub",("employee",),
            (AuthorizedVersion(self.doc,1,0),AuthorizedVersion(self.other,2,5)))
        self.registry=Registry(self.scope)
        self.identity=AuthenticatedIdentity(issuer="test",subject="b")
        self.settings=Settings(postgres_password="test-postgres-123",
            neo4j_password="test-neo4j-123",qdrant_api_key="test-qdrant-123",
            embedding_dimension=3,qdrant_collection="test")
        self.requests=[]
        self.row={"id":str(self.chunk),"score":0.9,"payload":{
            "chunk_id":str(self.chunk),"project_id":"reporthub","document_id":str(self.doc),
            "version":1,"acl_revision":0,"allowed_roles":["employee"]}}

    def repo(self,mutate=None):
        def handler(request):
            import json
            self.requests.append(json.loads(request.content))
            if mutate:
                mutate()
            return httpx.Response(200,json={"status":"ok","result":{"points":[self.row]}})
        return VectorRepository(self.settings,AuthorizationService(self.registry),
                                httpx.MockTransport(handler))

    def search(self,repo):
        return repo.search(self.identity,"reporthub",[1,0,0])

    def test_filter_exact_tuples(self):
        clauses=access_filter(self.scope)["must"][2]["should"]
        self.assertEqual(clauses[0]["must"][1]["match"]["value"],1)
        self.assertEqual(clauses[1]["must"][1]["match"]["value"],2)
        self.assertEqual(len(self.search(self.repo())),1)
        self.assertFalse(self.requests[0]["with_vector"])

    def test_cross_pair_denied(self):
        self.row["payload"]["version"]=2
        with self.assertRaises(VectorUnavailable):
            self.search(self.repo())

    def test_stale_revision_denied(self):
        self.row["payload"]["acl_revision"]=5
        with self.assertRaises(VectorUnavailable):
            self.search(self.repo())

    def test_wrong_project_denied(self):
        self.row["payload"]["project_id"]="billing"
        with self.assertRaises(VectorUnavailable):
            self.search(self.repo())

    def test_wrong_role_denied(self):
        self.row["payload"]["allowed_roles"]=["developer"]
        with self.assertRaises(VectorUnavailable):
            self.search(self.repo())

    def test_empty_scope_no_query(self):
        self.registry.scope=AccessScope(self.scope.user_id,"reporthub",("employee",),())
        self.assertEqual(self.search(self.repo()),[])
        self.assertEqual(self.requests,[])

    def test_revocation_during_read(self):
        with self.assertRaises(AccessDenied):
            self.search(self.repo(lambda: setattr(self.registry,"scope",None)))

    def test_invalid_vectors(self):
        for vector in ([0,0,0],[1,2],[float("nan"),0,1],[True,0,1]):
            with self.assertRaises(ValueError):
                checked_vector(vector,3)


if __name__=="__main__":
    unittest.main()
