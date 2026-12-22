import unittest
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.api.deps import AuthContext, current_session_id, current_user, get_db
from app.core.clock import utcnow
from app.core.config import CORS_ALLOWED_ORIGINS
from app.main import app
from app.services import todo as service


class TodoEditTests(unittest.TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.now = utcnow()
        self.row = SimpleNamespace(
            id='todo-a', user_id='user-a', source_type='deep', title='Original',
            goal='Goal', next_action='Next', due_date=date(2027, 1, 2),
            status='doing', version=2, stage_label='Stage', stage_completed=1,
            stage_total=3, completion_note=None, pause_reason=None, drop_reason=None,
            created_at=self.now, updated_at=self.now, completed_at=None,
            expires_at=self.now + timedelta(days=90),
        )
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[current_user] = lambda: AuthContext(
            user=SimpleNamespace(id='user-a'), session_id='session-a',
        )
        self.addCleanup(app.dependency_overrides.clear)
        self.lock = patch.object(service, 'lock_session_for_write')
        self.lock.start()
        self.addCleanup(self.lock.stop)
        guard = patch('pymysql.connect', side_effect=AssertionError('No real database'))
        guard.start()
        self.addCleanup(guard.stop)
        self.client = TestClient(app)
        self.headers = {'Origin': CORS_ALLOWED_ORIGINS[0], 'If-Match': '"2"'}
        self.body = {'title': 'New title', 'goal': 'New goal', 'next_action': 'New step', 'due_date': '2027-02-03'}
        self.db.execute.return_value.scalar_one_or_none.return_value = self.row

    def request(self, body=None, headers=None):
        return self.client.patch('/api/v1/todos/todo-a', json=body if body is not None else self.body,
                                 headers=headers if headers is not None else self.headers)

    def prepare_update(self, **changes):
        fresh = SimpleNamespace(**{**vars(self.row), **changes, 'version': self.row.version + 1})
        self.db.execute.side_effect = [
            MagicMock(scalar_one_or_none=lambda: self.row),
            SimpleNamespace(rowcount=1),
            MagicMock(scalar_one=lambda: fresh),
        ]

    def test_edit_four_fields_and_preserve_status(self):
        self.prepare_update(title='New title', goal='New goal', next_action='New step', due_date=date(2027, 2, 3))
        response = self.request()
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        for field, value in self.body.items():
            self.assertEqual(data[field], value)
        self.assertEqual(data['status'], 'doing')
        self.assertEqual(data['stage_goal'], {'label': 'Stage', 'completed': 1, 'total': 3})
        self.assertEqual(response.headers['etag'], '"3"')
        self.db.commit.assert_called_once()
        statement = self.db.execute.call_args_list[1].args[0]
        self.assertIn('todos.user_id', str(statement))
        self.assertIn('todos.version', str(statement))
        params = statement.compile().params
        self.assertIn('user-a', params.values())
        self.assertEqual(params['title'], 'New title')
        self.assertEqual(params['goal'], 'New goal')
        self.assertEqual(params['next_action'], 'New step')
        self.assertEqual(params['due_date'], date(2027, 2, 3))

    def test_clear_due_date(self):
        self.prepare_update(due_date=None)
        response = self.request({'due_date': None})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()['data']['due_date'])
        statement = self.db.execute.call_args_list[1].args[0]
        self.assertIsNone(statement.compile().params['due_date'])

    def test_conflict_does_not_write(self):
        response = self.request(headers={**self.headers, 'If-Match': '"1"'})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['error']['code'], 'VERSION_CONFLICT')
        self.db.commit.assert_not_called()
        self.assertEqual(self.row.title, 'Original')

    def test_invalid_text_does_not_write(self):
        for body in ({'title': '  '}, {'goal': 'x' * 501}, {'next_action': 'x' * 201}):
            with self.subTest(body=body):
                self.assertEqual(self.request(body).status_code, 422)
        self.db.commit.assert_not_called()

    def test_invalid_date_does_not_write(self):
        self.assertEqual(self.request({'due_date': '2027-02-30'}).status_code, 422)
        self.db.commit.assert_not_called()

    def test_version_required(self):
        self.assertEqual(self.request(headers={'Origin': self.headers['Origin']}).status_code, 428)
        self.db.commit.assert_not_called()

    def test_other_user_cannot_edit(self):
        self.db.execute.return_value.scalar_one_or_none.return_value = None
        response = self.request()
        self.assertEqual(response.status_code, 404)
        statement = self.db.execute.call_args.args[0]
        self.assertIn('todos.user_id', str(statement))
        self.assertIn('user-a', statement.compile().params.values())
        self.db.commit.assert_not_called()

    def test_unauthenticated_cannot_edit(self):
        del app.dependency_overrides[current_user]
        app.dependency_overrides[current_session_id] = lambda: 'session-a'
        self.db.execute.return_value.scalar_one_or_none.return_value = None
        response = self.request()
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['error']['code'], 'AUTH_REQUIRED')
        self.db.commit.assert_not_called()

    def test_untrusted_origin_cannot_edit(self):
        self.assertEqual(self.request(headers={**self.headers, 'Origin': 'https://untrusted.invalid'}).status_code, 403)
        self.db.commit.assert_not_called()

    def test_state_transition_after_edit(self):
        self.row.version = 3
        self.prepare_update(status='paused', pause_reason='Rest')
        response = self.request({'status': 'paused', 'status_note': 'Rest'}, {**self.headers, 'If-Match': '"3"'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['status'], 'paused')
        self.assertEqual(response.json()['data']['status_note'], 'Rest')
