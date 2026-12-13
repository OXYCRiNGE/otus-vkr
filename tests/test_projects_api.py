import unittest
from unittest.mock import Mock, MagicMock, patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.access import access_router, authorization_service
from app.config import Settings, get_settings
from app.repositories.registry import RegistryRepository, RegistryUnavailable
from app.security.authorization import AuthorizationService
from app.security.authentication import AuthenticationAdapter, AuthenticationError
from app.security.identity import AuthenticatedIdentity

ISSUER="http://localhost:8080/realms/devknowledge"


class ProjectsTest(unittest.TestCase):
    def setUp(self):
        self.identity=AuthenticatedIdentity(issuer=ISSUER,subject="user-a")
        self.settings=Settings(postgres_password="test-postgres-password",
            neo4j_password="test-neo4j-password",qdrant_api_key="test-qdrant-password")
        self.repo=Mock(spec=RegistryRepository)
        self.repo.list_projects.return_value=[("reporthub","ReportHub",["developer"])]
        self.app=FastAPI()
        self.app.include_router(access_router(ISSUER))
        self.app.dependency_overrides[get_settings]=lambda:self.settings
        self.app.dependency_overrides[authorization_service]=lambda:AuthorizationService(self.repo)

    def request(self,token="valid"):
        def authenticate(_,value):
            if value!="valid": raise AuthenticationError()
            return self.identity
        with patch.object(AuthenticationAdapter,"authenticate",authenticate):
            with TestClient(self.app) as client:
                return client.get("/api/v1/projects",
                    headers={"Authorization":"Bearer "+token} if token else {},
                    params={"subject":"other","role":"admin"})

    def test_list_only_current_identity(self):
        response=self.request()
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json(),[{"project_id":"reporthub","name":"ReportHub","roles":["developer"]}])
        self.assertEqual(response.headers["Cache-Control"],"no-store")
        self.repo.list_projects.assert_called_once_with(self.identity)

    def test_empty_membership(self):
        self.repo.list_projects.return_value=[]
        self.assertEqual(self.request().json(),[])

    def test_no_authentication(self):
        for token in ("","invalid"):
            self.assertEqual(self.request(token).status_code,401)
        self.repo.list_projects.assert_not_called()

    def test_registry_failure(self):
        self.repo.list_projects.side_effect=RegistryUnavailable("private details")
        response=self.request()
        self.assertEqual((response.status_code,response.json()),
            (503,{"detail":"Authorization service unavailable"}))

    def test_repository_sql(self):
        connect=MagicMock()
        conn=connect.return_value.__enter__.return_value
        conn.execute.return_value.fetchall.return_value=[("reporthub","ReportHub",["developer"])]
        result=RegistryRepository(self.settings,connect).list_projects(self.identity)
        self.assertEqual(result,[("reporthub","ReportHub",["developer"])])
        sql,params=conn.execute.call_args.args
        self.assertEqual(params,(ISSUER,"user-a"))
        self.assertIn("u.is_active",sql)
        self.assertIn("r.project_id=m.project_id",sql)
        self.assertIn("r.user_id=m.user_id",sql)
        self.assertIn("default_transaction_read_only=on",connect.call_args.kwargs["options"])


if __name__=="__main__":
    unittest.main()
