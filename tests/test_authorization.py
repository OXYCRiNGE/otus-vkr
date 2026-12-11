from uuid import uuid4
from unittest.mock import Mock, MagicMock
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.access import access_router, authorization_service
from app.config import Settings, get_settings
from app.security.authentication import AuthenticationAdapter, AuthenticationError
from app.security.identity import AuthenticatedIdentity
from app.security.access_scope import AccessScope, AuthorizedVersion
from app.security.authorization import AuthorizationService, AccessDenied
from app.repositories.registry import RegistryRepository, RegistryUnavailable, SCOPE_SQL

ISSUER = 'http://localhost:8080/realms/devknowledge'
A = AuthenticatedIdentity(issuer=ISSUER, subject='subject-A', username='developer')
B = AuthenticatedIdentity(issuer=ISSUER, subject='subject-B', username='employee')
UID, PUB, PRIVATE = uuid4(), uuid4(), uuid4()
PUBLIC = AuthorizedVersion(PUB, 1, 0)
SECRET = AuthorizedVersion(PRIVATE, 2, 0)

@pytest.fixture
def settings():
    return Settings(postgres_password='test-postgres-password', neo4j_password='test-neo4j-password', qdrant_api_key='test-qdrant-password')

@pytest.fixture
def repo():
    return Mock(spec=RegistryRepository)

@pytest.fixture
def client(repo, settings, monkeypatch):
    app = FastAPI()
    app.include_router(access_router(ISSUER))
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[authorization_service] = lambda: AuthorizationService(repo)
    def authenticate(_, token):
        if token == 'a': return A
        if token == 'b': return B
        raise AuthenticationError()
    monkeypatch.setattr(AuthenticationAdapter, 'authenticate', authenticate)
    return TestClient(app)

@pytest.mark.parametrize('identity,roles,docs',[(A,('developer',),(PUBLIC,SECRET)),(B,('employee',),(PUBLIC,))])
def test_scope(repo, identity, roles, docs):
    repo.read_scope.return_value = AccessScope(UID,'reporthub',roles,docs)
    scope = AuthorizationService(repo).current_scope(identity,'reporthub')
    assert scope.roles == roles and scope.documents == docs
    repo.read_scope.assert_called_once_with(identity,'reporthub')

@pytest.mark.parametrize('scope',[None,AccessScope(UID,'other',('developer',),()),AccessScope(UID,'reporthub',(),())])
def test_deny_scope(repo,scope):
    repo.read_scope.return_value=scope
    with pytest.raises(AccessDenied): AuthorizationService(repo).current_scope(A,'reporthub')

def test_empty_document_scope(repo):
    repo.read_scope.return_value=AccessScope(UID,'reporthub',('employee',),())
    assert AuthorizationService(repo).current_scope(B,'reporthub').documents == ()

def test_revoke_and_version_change(repo):
    repo.read_scope.side_effect=[AccessScope(UID,'reporthub',('developer',),(SECRET,)),AccessScope(UID,'reporthub',('developer',),(AuthorizedVersion(PRIVATE,3,1),)),None]
    service=AuthorizationService(repo)
    assert service.require_version(A,'reporthub',PRIVATE,2)==SECRET
    with pytest.raises(AccessDenied): service.require_version(A,'reporthub',PRIVATE,2)
    with pytest.raises(AccessDenied): service.require_version(A,'reporthub',PRIVATE,3)
    assert repo.read_scope.call_count==3

def test_private_not_allowed(repo):
    repo.read_scope.return_value=AccessScope(UID,'reporthub',('employee',),(PUBLIC,))
    with pytest.raises(AccessDenied): AuthorizationService(repo).require_version(B,'reporthub',PRIVATE,2)

@pytest.mark.parametrize('rows,expected', [([],None),([(UID,'reporthub',['employee'],None,None,None)],()), ([(UID,'reporthub',['employee'],PUB,1,0)],(PUBLIC,))])
def test_repository(settings,rows,expected):
    connect=MagicMock()
    conn=connect.return_value.__enter__.return_value
    conn.execute.return_value.fetchall.return_value=rows
    result=RegistryRepository(settings,connect).read_scope(B,'reporthub')
    conn.execute.assert_called_once_with(SCOPE_SQL,(B.issuer,B.subject,'reporthub'))
    assert (result.documents if result else None)==expected
    assert 'default_transaction_read_only=on' in connect.call_args.kwargs['options']

def test_registry_failure(settings):
    connect=Mock(side_effect=RuntimeError('private details'))
    with pytest.raises(RegistryUnavailable): RegistryRepository(settings,connect).read_scope(A,'reporthub')

@pytest.mark.parametrize('token',['','invalid'])
def test_http_401(client,repo,token):
    response=client.get('/api/v1/projects/reporthub/access',headers={'Authorization':f'Bearer {token}'} if token else {})
    assert response.status_code==401
    repo.read_scope.assert_not_called()

@pytest.mark.parametrize('token,identity,role',[('a',A,'developer'),('b',B,'employee')])
def test_http_200(client,repo,token,identity,role):
    repo.read_scope.return_value=AccessScope(UID,'reporthub',(role,),(PUBLIC,))
    response=client.get('/api/v1/projects/reporthub/access',headers={'Authorization':f'Bearer {token}'},params={'role':'admin','subject':'another'})
    assert response.status_code==200
    assert response.json()=={'project_id':'reporthub','roles':[role]}
    repo.read_scope.assert_called_once_with(identity,'reporthub')

def test_http_403(client,repo):
    repo.read_scope.return_value=None
    response=client.get('/api/v1/projects/unknown/access',headers={'Authorization':'Bearer a'})
    assert response.status_code==403 and response.json()=={'detail':'Access denied'}

def test_http_503(client,repo):
    repo.read_scope.side_effect=RegistryUnavailable('private details')
    response=client.get('/api/v1/projects/reporthub/access',headers={'Authorization':'Bearer a'})
    assert response.status_code==503 and response.json()=={'detail':'Authorization service unavailable'}
