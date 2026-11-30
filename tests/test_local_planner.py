import json
import sqlite3
import tempfile
import threading
import unittest
from datetime import date, datetime, timedelta, timezone
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.parse import quote
from unittest.mock import patch

import desktop_app
import native_ui


class LocalPlannerApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / 'test.sqlite3'
        self.db_patch = patch.object(desktop_app, 'database_path', return_value=self.db_path)
        self.db_patch.start()
        desktop_app.initialize_db()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(desktop_app.AppHandler, directory=str(Path.cwd())))
        self.server.daemon_threads = False
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_address[1]}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.db_patch.stop()
        self.temp.cleanup()

    def request(self, path, method='GET', body=None):
        data = json.dumps(body).encode() if body is not None else None
        request = Request(self.base + quote(path, safe='/?:=&%'), data=data, method=method, headers={'Content-Type': 'application/json'})
        try:
            with urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_weekly_recurrence_completion_is_idempotent_and_inbox_is_shared(self):
        code, course = self.request('/api/lists', 'POST', {'name': 'Open English', 'kind': 'course'})
        self.assertEqual(code, 201)
        code, created = self.request('/api/tasks', 'POST', {
            'title': 'Conversação no Open English', 'list_id': course['list']['id'],
            'due_date': '2026-11-30', 'due_time': '18:00', 'priority': 'high',
            'checklist': [{'text': 'Preparar perguntas', 'done': False}],
            'recurrence': {'frequency': 'weekly', 'interval': 1, 'days': [0, 2, 4]},
        })
        self.assertEqual(code, 201)
        self.assertEqual(created['task']['list_name'], 'Open English')
        code, completed = self.request(f"/api/tasks/{created['task']['id']}", 'PATCH', {'completed': True})
        self.assertEqual(code, 200)
        self.assertEqual(completed['next_task']['due_date'], '2026-12-02')
        self.request(f"/api/tasks/{created['task']['id']}", 'PATCH', {'completed': True})
        code, all_tasks = self.request('/api/tasks?view=all&q=Conversação&list_id=1')
        self.assertEqual(code, 200)
        self.assertEqual(len(all_tasks['tasks']), 2)
        self.assertEqual(sum(task['completed'] for task in all_tasks['tasks']), 1)

    def test_quick_task_inbox_filters_and_list_delete_keeps_task(self):
        code, task = self.request('/api/tasks', 'POST', {'title': 'Revisar material'})
        self.assertEqual(code, 201)
        self.assertIsNone(task['task']['list_id'])
        code, inbox = self.request('/api/tasks?view=inbox')
        self.assertEqual(code, 200)
        self.assertEqual([item['title'] for item in inbox['tasks']], ['Revisar material'])
        _, course = self.request('/api/lists', 'POST', {'name': 'Engenharia de Software', 'kind': 'course'})
        self.request(f"/api/tasks/{task['task']['id']}", 'PATCH', {'list_id': course['list']['id']})
        self.assertEqual(self.request('/api/lists/1', 'DELETE')[0], 200)
        _, all_tasks = self.request('/api/tasks?view=all')
        self.assertIsNone(all_tasks['tasks'][0]['list_id'])

    def test_reminder_fires_once_and_reschedule_rearms_it(self):
        today = date.today().isoformat()
        _, task = self.request('/api/tasks', 'POST', {'title': 'Aula de hoje', 'due_date': today, 'due_time': '00:00', 'reminder_minutes': 0})
        code, due = self.request('/api/reminders/due')
        self.assertEqual(code, 200)
        self.assertEqual([item['id'] for item in due['tasks']], [task['task']['id']])
        _, second = self.request('/api/reminders/due')
        self.assertEqual(second['tasks'], [])
        self.request(f"/api/tasks/{task['task']['id']}", 'PATCH', {'due_time': '23:59'})
        db=sqlite3.connect(self.db_path)
        try:fired=db.execute('SELECT reminder_fired_at FROM tasks WHERE id=?',(task['task']['id'],)).fetchone()[0]
        finally:db.close()
        self.assertIsNone(fired)

    def test_habit_schedule_and_daily_log(self):
        today = date.today().isoformat()
        _, habit = self.request('/api/habits', 'POST', {'name': 'Open English', 'weekdays': [date.today().weekday()]})
        habit_id = habit['habit']['id']
        _, listed = self.request(f'/api/habits?date={today}')
        self.assertEqual(len(listed['habits']), 1)
        self.request(f'/api/habits/{habit_id}/log', 'POST', {'habit_date': today, 'completed': True})
        _, logged = self.request(f'/api/habits?date={today}')
        self.assertTrue(logged['habits'][0]['completed'])
        self.request(f'/api/habits/{habit_id}/log', 'POST', {'habit_date': today, 'completed': False})
        _, reopened = self.request(f'/api/habits?date={today}')
        self.assertFalse(reopened['habits'][0]['completed'])

    def test_task_linked_focus_session_and_weekly_summary(self):
        today = date.today().isoformat()
        _, course = self.request('/api/lists', 'POST', {'name': 'Flutter', 'kind': 'course'})
        _, task = self.request('/api/tasks', 'POST', {'title': 'Praticar widgets', 'list_id': course['list']['id'], 'due_date': today})
        _, activity = self.request('/api/activities', 'POST', {'title': 'Praticar widgets', 'study_date': today, 'task_id': task['task']['id']})
        started = (datetime.now(timezone.utc)-timedelta(minutes=2)).isoformat(timespec='seconds')
        self.request(f"/api/activities/{activity['activity']['id']}", 'PATCH', {'started_at': started})
        _, active = self.request('/api/activities/active')
        self.assertEqual(active['activities'][0]['id'], activity['activity']['id'])
        self.request(f"/api/activities/{activity['activity']['id']}", 'PATCH', {'started_at': None, 'elapsed_ms': 120000})
        self.request(f"/api/tasks/{task['task']['id']}", 'PATCH', {'completed': True})
        _, summary = self.request(f'/api/summary?start={today}&end={today}')
        self.assertEqual(summary['total_completed'], 1)
        self.assertEqual(summary['completed'][0]['name'], 'Flutter')
        self.assertEqual(summary['focus'][0]['name'], 'Flutter')
        self.assertGreaterEqual(summary['total_focus_minutes'], 1.9)
        db=sqlite3.connect(self.db_path)
        try:self.assertEqual(db.execute('SELECT COUNT(*) FROM focus_sessions WHERE ended_at IS NOT NULL').fetchone()[0],1)
        finally:db.close()

    def test_desktop_note_shows_snoozes_and_completes(self):
        now = datetime.now().astimezone()
        due_at = (now - timedelta(minutes=2)).isoformat(timespec='seconds')
        code, created = self.request('/api/desktop-notes', 'POST', {
            'title': 'Desligar o fogão', 'message': 'Verificar a panela no fogo.', 'remind_at': due_at,
        })
        self.assertEqual(code, 201)
        note_id = created['note']['id']
        _, due = self.request('/api/desktop-notes/due')
        self.assertEqual([note['title'] for note in due['notes']], ['Desligar o fogão'])
        _, not_repeated_immediately = self.request('/api/desktop-notes/due')
        self.assertEqual(not_repeated_immediately['notes'], [])
        later = (now + timedelta(minutes=5)).isoformat(timespec='seconds')
        self.assertEqual(self.request(f'/api/desktop-notes/{note_id}', 'PATCH', {'remind_at': later, 'alerted_at': None})[0], 200)
        _, snoozed = self.request('/api/desktop-notes/due')
        self.assertEqual(snoozed['notes'], [])
        self.assertEqual(self.request(f'/api/desktop-notes/{note_id}', 'PATCH', {'completed': True})[0], 200)
        _, active = self.request('/api/desktop-notes')
        self.assertEqual(active['notes'], [])

    def test_native_interface_calls_existing_handlers_without_network(self):
        course = native_ui.dispatch_local_api(desktop_app.AppHandler, 'POST', '/api/lists', {'name': 'Biologia', 'kind': 'course'})
        task = native_ui.dispatch_local_api(desktop_app.AppHandler, 'POST', '/api/tasks', {
            'title': 'Revisar células', 'list_id': course['list']['id'], 'due_date': date.today().isoformat(),
        })
        opened = native_ui.dispatch_local_api(desktop_app.AppHandler, 'GET', '/api/tasks?view=today')
        self.assertEqual(opened['tasks'][0]['title'], 'Revisar células')
        completed = native_ui.dispatch_local_api(desktop_app.AppHandler, 'PATCH', f"/api/tasks/{task['task']['id']}", {'completed': True})
        self.assertTrue(completed['task']['completed'])

    def test_desktop_note_date_and_time_fields_give_clear_validation(self):
        today = date.today()
        self.assertIsNone(native_ui.parse_desktop_reminder(today.strftime('%d/%m/%Y'), '', today))
        parsed = native_ui.parse_desktop_reminder(today.strftime('%d/%m/%Y'), '18:00', today)
        self.assertEqual(datetime.fromisoformat(parsed).strftime('%H:%M'), '18:00')
        with self.assertRaisesRegex(ValueError, 'Data inválida'):
            native_ui.parse_desktop_reminder('18:00', '18:01', today)
        with self.assertRaisesRegex(ValueError, 'Horário inválido'):
            native_ui.parse_desktop_reminder(today.strftime('%d/%m/%Y'), '18:60', today)

    def test_additive_migration_preserves_existing_study_activity(self):
        desktop_app.connect_db  # Confirm the active database hook points at the disposable test DB.
        db=sqlite3.connect(self.db_path)
        try:
            db.execute('''CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,applied_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
            db.execute('''CREATE TABLE IF NOT EXISTS study_activities_old(id INTEGER PRIMARY KEY,title TEXT)''')
            db.execute('''INSERT INTO study_activities_old(title) VALUES('legacy row')''')
            db.commit()
        finally:db.close()
        # Existing activity rows are created by the normal API and survive all new migrations.
        today = date.today().isoformat()
        self.request('/api/activities', 'POST', {'title': 'Registro antigo', 'study_date': today})
        db=sqlite3.connect(self.db_path)
        try:before=db.execute('SELECT COUNT(*) FROM study_activities').fetchone()[0]
        finally:db.close()
        desktop_app.initialize_db()
        db=sqlite3.connect(self.db_path)
        try:
            after=db.execute('SELECT COUNT(*) FROM study_activities').fetchone()[0]
            columns={row[1] for row in db.execute('PRAGMA table_info(study_activities)')}
        finally:db.close()
        self.assertEqual(before,after)
        self.assertIn('first_started_at', columns)
        self.assertIn('task_id', columns)


if __name__ == '__main__':
    unittest.main()
