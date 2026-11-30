import multiprocessing
import sys
from pathlib import Path
from datetime import datetime as datetime_now


def log_startup(message):
    try:
        base = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
        folder = base / 'dados'
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / 'startup.log').open('a', encoding='utf-8') as log:
            log.write(f'[{datetime_now.now().isoformat(timespec="seconds")}] {message}\n')
            log.flush()
    except Exception:
        pass


log_startup('Processo Python iniciado.')
if __name__ == '__main__':
    log_startup('Executando freeze_support.')
    multiprocessing.freeze_support()
    log_startup('freeze_support concluido.')

from http.server import SimpleHTTPRequestHandler
from datetime import date, datetime, timedelta
import calendar
import ctypes
import hashlib
from contextlib import contextmanager
import json
import mimetypes
import re
import sqlite3
import traceback
from urllib.parse import parse_qs, urlparse

_single_instance_mutex = None
mimetypes.add_type('text/javascript', '.js')
mimetypes.add_type('application/manifest+json', '.webmanifest')


def database_path():
    base = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
    folder = base / 'dados'
    folder.mkdir(parents=True, exist_ok=True)
    return folder / 'meu_ritmo.sqlite3'


@contextmanager
def connect_db():
    connection = sqlite3.connect(database_path(), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_db():
    with connect_db() as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript('''
            CREATE TABLE IF NOT EXISTS study_days (
                study_date TEXT PRIMARY KEY,
                notes TEXT NOT NULL DEFAULT '',
                reminders TEXT NOT NULL DEFAULT '[]',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS study_activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                study_date TEXT NOT NULL,
                title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 70),
                category TEXT NOT NULL DEFAULT 'study' CHECK(category IN ('study','exercise','other')),
                target_minutes INTEGER CHECK(target_minutes IS NULL OR target_minutes BETWEEN 1 AND 600),
                elapsed_ms INTEGER NOT NULL DEFAULT 0 CHECK(elapsed_ms >= 0),
                started_at TEXT,
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                first_started_at TEXT
            );
            CREATE INDEX IF NOT EXISTS study_activities_date_idx ON study_activities(study_date);
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            INSERT OR IGNORE INTO schema_migrations(version) VALUES (1);
            CREATE TABLE IF NOT EXISTS agenda_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 100),
                description TEXT NOT NULL DEFAULT '',
                event_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'study'
                    CHECK(category IN ('study','class','exam','revision','appointment','other')),
                priority TEXT NOT NULL DEFAULT 'medium'
                    CHECK(priority IN ('low','medium','high','urgent')),
                color TEXT NOT NULL DEFAULT '#59799b',
                recurrence TEXT,
                reminders TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS agenda_events_date_idx ON agenda_events(event_date);
            CREATE TABLE IF NOT EXISTS task_lists (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                kind TEXT NOT NULL DEFAULT 'list' CHECK(kind IN ('list','course')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 160),
                description TEXT NOT NULL DEFAULT '',
                list_id INTEGER REFERENCES task_lists(id) ON DELETE SET NULL,
                due_date TEXT,
                due_time TEXT,
                priority TEXT NOT NULL DEFAULT 'medium' CHECK(priority IN ('low','medium','high','urgent')),
                checklist TEXT NOT NULL DEFAULT '[]',
                completed INTEGER NOT NULL DEFAULT 0,
                recurrence TEXT,
                series_id INTEGER,
                occurrence_date TEXT,
                reminder_minutes INTEGER,
                reminder_fired_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS tasks_due_date_idx ON tasks(due_date, due_time);
            CREATE INDEX IF NOT EXISTS tasks_list_idx ON tasks(list_id, completed);
            CREATE INDEX IF NOT EXISTS tasks_series_idx ON tasks(series_id, occurrence_date);
            INSERT OR IGNORE INTO schema_migrations(version) VALUES (2);
        ''')
        columns = {row['name'] for row in db.execute('PRAGMA table_info(study_activities)')}
        if 'first_started_at' not in columns:
            db.execute('ALTER TABLE study_activities ADD COLUMN first_started_at TEXT')
        db.execute('INSERT OR IGNORE INTO schema_migrations(version) VALUES (3)')
        db.execute('INSERT OR IGNORE INTO schema_migrations(version) VALUES (4)')
        task_columns={row['name'] for row in db.execute('PRAGMA table_info(tasks)')}
        if 'completed_at' not in task_columns:db.execute('ALTER TABLE tasks ADD COLUMN completed_at TEXT')
        activity_columns={row['name'] for row in db.execute('PRAGMA table_info(study_activities)')}
        if 'task_id' not in activity_columns:db.execute('ALTER TABLE study_activities ADD COLUMN task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL')
        if 'focus_session_id' not in activity_columns:db.execute('ALTER TABLE study_activities ADD COLUMN focus_session_id INTEGER')
        db.executescript('''
            CREATE TABLE IF NOT EXISTS focus_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                activity_id INTEGER REFERENCES study_activities(id) ON DELETE SET NULL,
                task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
                list_label TEXT,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                duration_seconds INTEGER NOT NULL DEFAULT 0 CHECK(duration_seconds>=0),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS focus_sessions_started_idx ON focus_sessions(started_at);
            CREATE TABLE IF NOT EXISTS study_habits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 120),
                list_id INTEGER REFERENCES task_lists(id) ON DELETE SET NULL,
                weekdays TEXT NOT NULL DEFAULT '[0,1,2,3,4,5,6]',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS habit_logs (
                habit_id INTEGER NOT NULL REFERENCES study_habits(id) ON DELETE CASCADE,
                habit_date TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(habit_id,habit_date)
            );
            INSERT OR IGNORE INTO schema_migrations(version) VALUES (5);
            CREATE TABLE IF NOT EXISTS desktop_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 140),
                message TEXT NOT NULL DEFAULT '',
                remind_at TEXT,
                alerted_at TEXT,
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS desktop_notes_due_idx ON desktop_notes(completed,remind_at,alerted_at);
            INSERT OR IGNORE INTO schema_migrations(version) VALUES (6);
        ''')
        focus_columns={row['name'] for row in db.execute('PRAGMA table_info(focus_sessions)')}
        if 'list_label' not in focus_columns:db.execute('ALTER TABLE focus_sessions ADD COLUMN list_label TEXT')


def acquire_single_instance():
    global _single_instance_mutex
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    ctypes.set_last_error(0)
    mutex_key = hashlib.sha256(str(Path(sys.executable).resolve()).lower().encode('utf-8')).hexdigest()[:12]
    mutex_name = f'Local\\MeuRitmoDesktopApp-{mutex_key}'
    log_startup(f'Criando bloqueio de instância: {mutex_name}.')
    handle = kernel32.CreateMutexW(None, False, mutex_name)
    if not handle:
        raise OSError(ctypes.get_last_error(), 'Não foi possível criar o bloqueio de instância única.')
    if ctypes.get_last_error() == 183:
        kernel32.CloseHandle(handle)
        ctypes.windll.user32.MessageBoxW(
            0,
            'O Meu Ritmo já está aberto ou iniciando. Aguarde a janela aparecer antes de clicar novamente.',
            'Meu Ritmo',
            0x40,
        )
        return False
    _single_instance_mutex = handle
    log_startup('Bloqueio de instância obtido.')
    return True


def valid_iso_date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def add_months(value, months):
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, min(value.day, calendar.monthrange(year, month)[1]))


def event_occurrences(event, start, end):
    first = valid_iso_date(event['event_date'])
    if first is None or first > end:
        return []
    recurrence = json.loads(event['recurrence']) if event['recurrence'] else None
    if not recurrence:
        return [first] if first >= start else []
    frequency = recurrence.get('frequency')
    interval = max(1, min(int(recurrence.get('interval', 1)), 365))
    until = valid_iso_date(recurrence.get('until')) if recurrence.get('until') else None
    found = []
    if frequency in ('daily', 'weekly'):
        step = interval * (7 if frequency == 'weekly' else 1)
        count = max(0, (start - first).days // step)
        current = first + timedelta(days=count * step)
        if current < start:
            current += timedelta(days=step)
        while current <= end and (until is None or current <= until):
            found.append(current)
            current += timedelta(days=step)
    elif frequency in ('monthly', 'yearly'):
        if frequency == 'monthly':
            step_months = interval
            count = max(0, ((start.year - first.year) * 12 + start.month - first.month) // step_months)
            current = add_months(first, count * step_months)
            if current < start:
                count += 1
                current = add_months(first, count * step_months)
        else:
            step_months = interval * 12
            count = max(0, (start.year - first.year) // interval)
            current = add_months(first, count * step_months)
            if current < start:
                count += 1
                current = add_months(first, count * step_months)
        while current <= end and (until is None or current <= until):
            found.append(current)
            count += 1
            current = add_months(first, count * step_months)
    return found


def event_json(row, occurrence):
    result = dict(row)
    result['reminders'] = json.loads(result['reminders'])
    result['recurrence'] = json.loads(result['recurrence']) if result['recurrence'] else None
    result['occurrence_date'] = occurrence.isoformat()
    return result


def parse_event_payload(body):
    title = str(body.get('title', '')).strip()
    event_date = body.get('event_date', '')
    start_time, end_time = body.get('start_time', ''), body.get('end_time', '')
    category = body.get('category', 'study')
    priority = body.get('priority', 'medium')
    recurrence = body.get('recurrence')
    reminders = body.get('reminders', [])
    categories = {'study', 'class', 'exam', 'revision', 'appointment', 'other'}
    priorities = {'low', 'medium', 'high', 'urgent'}
    if not 1 <= len(title) <= 100 or valid_iso_date(event_date) is None:
        raise ValueError('Informe título e data válidos.')
    if not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', start_time) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', end_time) or start_time >= end_time:
        raise ValueError('Confira os horários inicial e final.')
    if category not in categories or priority not in priorities:
        raise ValueError('Categoria ou prioridade inválida.')
    if recurrence is not None:
        if not isinstance(recurrence, dict) or recurrence.get('frequency') not in {'daily', 'weekly', 'monthly', 'yearly'}:
            raise ValueError('Recorrência inválida.')
        recurrence = {'frequency': recurrence['frequency'], 'interval': max(1, min(int(recurrence.get('interval', 1)), 365)), 'until': recurrence.get('until') or None}
        if recurrence['until'] and valid_iso_date(recurrence['until']) is None:
            raise ValueError('A data final da recorrência é inválida.')
        if recurrence['until'] and recurrence['until'] < event_date:
            raise ValueError('A data final da recorrência precisa ser igual ou posterior à data inicial.')
    if not isinstance(reminders, list) or any(not isinstance(x, int) or x < 0 or x > 10080 for x in reminders):
        raise ValueError('Lembretes devem ser minutos de antecedência entre 0 e 10080.')
    color = str(body.get('color', '#59799b'))
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
        raise ValueError('Cor inválida.')
    return {'title': title, 'description': str(body.get('description', ''))[:4000],
            'event_date': event_date, 'start_time': start_time, 'end_time': end_time,
            'category': category, 'priority': priority, 'color': color,
            'recurrence': json.dumps(recurrence, ensure_ascii=False) if recurrence else None,
            'reminders': json.dumps(reminders)}


def get_conflicts(db, event_date, start_time, end_time, exclude_id=None):
    day = valid_iso_date(event_date)
    rows = db.execute('SELECT * FROM agenda_events WHERE event_date <= ? AND (event_date = ? OR recurrence IS NOT NULL)',
                      (event_date, event_date)).fetchall()
    conflicts = []
    for row in rows:
        if exclude_id is not None and row['id'] == exclude_id:
            continue
        if day not in event_occurrences(row, day, day):
            continue
        if start_time < row['end_time'] and end_time > row['start_time']:
            conflicts.append({'id': row['id'], 'title': row['title'], 'start_time': row['start_time'], 'end_time': row['end_time']})
    return conflicts


def normalize_checklist(value):
    if value is None: return []
    if not isinstance(value, list) or len(value) > 100: raise ValueError('A lista de verificação deve ter até 100 itens.')
    result=[]
    for item in value:
        if isinstance(item,str): text,done=item.strip(),False
        elif isinstance(item,dict): text,done=str(item.get('text','')).strip(),bool(item.get('done'))
        else: raise ValueError('Item da lista de verificação inválido.')
        if text: result.append({'text':text[:200],'done':done})
    return result


def normalize_recurrence(value,due_date):
    if value in (None,'',{}): return None
    if not isinstance(value,dict): raise ValueError('Repetição inválida.')
    frequency=value.get('frequency')
    if frequency not in ('daily','weekdays','weekly','monthly'): raise ValueError('Escolha uma repetição diária, dias úteis, semanal ou mensal.')
    if valid_iso_date(due_date) is None: raise ValueError('Uma tarefa recorrente precisa ter uma data.')
    try: interval=int(value.get('interval',1))
    except (TypeError,ValueError): interval=1
    result={'frequency':frequency,'interval':max(1,min(interval,52)),'anchor_date':value.get('anchor_date') or due_date}
    if frequency=='weekly':
        days=value.get('days',[])
        if not isinstance(days,list): raise ValueError('Selecione os dias da semana para repetir.')
        result['days']=sorted({int(day) for day in days if str(day).isdigit() and 0<=int(day)<=6})
        if not result['days']: raise ValueError('Selecione ao menos um dia da semana.')
    return result


def next_task_occurrence(after_date,recurrence):
    current=valid_iso_date(after_date)
    if current is None or not recurrence: return None
    anchor=valid_iso_date(recurrence.get('anchor_date')) or current
    frequency=recurrence.get('frequency');interval=max(1,int(recurrence.get('interval',1)))
    for offset in range(1,3661):
        candidate=current+timedelta(days=offset)
        if frequency=='daily' and (candidate-anchor).days%interval==0: return candidate.isoformat()
        if frequency=='weekdays' and candidate.weekday()<5: return candidate.isoformat()
        if frequency=='weekly':
            base_monday=anchor-timedelta(days=anchor.weekday());week_index=(candidate-base_monday).days//7
            if week_index>=0 and week_index%interval==0 and candidate.weekday() in recurrence.get('days',[]): return candidate.isoformat()
        if frequency=='monthly':
            month_index=(candidate.year-anchor.year)*12+candidate.month-anchor.month
            if month_index>=0 and month_index%interval==0 and candidate.day==min(anchor.day,calendar.monthrange(candidate.year,candidate.month)[1]): return candidate.isoformat()
    return None


def task_json(row):
    item=dict(row);item['completed']=bool(item['completed'])
    item['checklist']=json.loads(item['checklist']) if item.get('checklist') else []
    item['recurrence']=json.loads(item['recurrence']) if item.get('recurrence') else None
    return item


def parse_task_fields(body,current=None):
    fields={}
    if 'title' in body:
        title=str(body.get('title','')).strip()
        if not 1<=len(title)<=160: raise ValueError('O título deve ter de 1 a 160 caracteres.')
        fields['title']=title
    if 'description' in body: fields['description']=str(body.get('description',''))[:8000]
    if 'list_id' in body:
        list_id=body.get('list_id');fields['list_id']=int(list_id) if list_id not in (None,'') else None
    if 'due_date' in body:
        due=body.get('due_date') or None
        if due is not None and valid_iso_date(due) is None: raise ValueError('Data inválida.')
        fields['due_date']=due
    if 'due_time' in body:
        due_time=body.get('due_time') or None
        if due_time is not None and not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d',str(due_time)): raise ValueError('Horário inválido.')
        fields['due_time']=due_time
    if 'priority' in body:
        if body['priority'] not in ('low','medium','high','urgent'): raise ValueError('Prioridade inválida.')
        fields['priority']=body['priority']
    if 'checklist' in body: fields['checklist']=json.dumps(normalize_checklist(body['checklist']),ensure_ascii=False)
    if 'recurrence' in body:
        recurrence=normalize_recurrence(body.get('recurrence'),fields.get('due_date',current['due_date'] if current else None))
        fields['recurrence']=json.dumps(recurrence,ensure_ascii=False) if recurrence else None
    if 'reminder_minutes' in body:
        reminder=body.get('reminder_minutes')
        if reminder in (None,''): fields['reminder_minutes']=None
        else:
            reminder=int(reminder)
            if not 0<=reminder<=10080: raise ValueError('Lembrete entre 0 e 10080 minutos.')
            fields['reminder_minutes']=reminder
    if current is None and 'title' not in fields: raise ValueError('Informe o título da tarefa.')
    due=fields.get('due_date',current['due_date'] if current else None)
    time_value=fields.get('due_time',current['due_time'] if current else None)
    recurrence=fields.get('recurrence',current['recurrence'] if current else None)
    reminder=fields.get('reminder_minutes',current['reminder_minutes'] if current else None)
    if recurrence and not due: raise ValueError('Uma tarefa recorrente precisa ter uma data.')
    if reminder is not None and (not due or not time_value): raise ValueError('Defina data e horário para usar um lembrete.')
    return fields


class AppHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, directory=None, **kwargs):
        super().__init__(*args, directory=directory, **kwargs)

    def send_json(self, payload, status=200):
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def read_json(self):
        length = int(self.headers.get('Content-Length', '0'))
        if length > 1_000_000:
            raise ValueError('Dados enviados excedem o limite permitido.')
        return json.loads(self.rfile.read(length).decode('utf-8') or '{}')

    def do_GET(self):
        if not self.path.startswith('/api/'):
            return super().do_GET()
        try:
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            if parsed.path == '/api/events':
                start = valid_iso_date(query.get('start', [''])[0])
                end = valid_iso_date(query.get('end', [''])[0])
                if start is None or end is None or end < start or (end - start).days > 370:
                    return self.send_json({'error': 'Período de agenda inválido.'}, 400)
                with connect_db() as db:
                    rows = db.execute('SELECT * FROM agenda_events WHERE event_date <= ? AND (event_date >= ? OR recurrence IS NOT NULL) ORDER BY event_date, start_time',
                                      (end.isoformat(), start.isoformat())).fetchall()
                events = [event_json(row, occurrence) for row in rows for occurrence in event_occurrences(row, start, end)]
                events.sort(key=lambda item: (item['occurrence_date'], item['start_time'], item['title'].casefold()))
                return self.send_json({'events': events})
            if parsed.path == '/api/lists':
                with connect_db() as db:
                    rows=db.execute('SELECT * FROM task_lists ORDER BY kind,name COLLATE NOCASE').fetchall()
                return self.send_json({'lists':[dict(row) for row in rows]})
            if parsed.path == '/api/tasks':
                view=query.get('view',['all'])[0];today=date.today();where=[];values=[]
                if view=='today': where.append('completed=0 AND due_date<=?');values.append(today.isoformat())
                elif view=='next7': where.append('completed=0 AND due_date>=? AND due_date<=?');values.extend([today.isoformat(),(today+timedelta(days=6)).isoformat()])
                elif view=='inbox': where.append('completed=0 AND list_id IS NULL')
                elif view=='completed': where.append('completed=1')
                elif view=='overdue': where.append('completed=0 AND due_date<?');values.append(today.isoformat())
                elif view=='range':
                    start=query.get('start',[''])[0];end=query.get('end',[''])[0]
                    if valid_iso_date(start) is None or valid_iso_date(end) is None or end<start:return self.send_json({'error':'Período inválido.'},400)
                    where.append('due_date>=? AND due_date<=?');values.extend([start,end])
                elif view not in ('all',''):return self.send_json({'error':'Visualização de tarefas inválida.'},400)
                if query.get('list_id',[''])[0]:where.append('list_id=?');values.append(int(query['list_id'][0]))
                if query.get('priority',[''])[0]:where.append('priority=?');values.append(query['priority'][0])
                if query.get('status',[''])[0]=='open':where.append('completed=0')
                elif query.get('status',[''])[0]=='completed':where.append('completed=1')
                if query.get('q',[''])[0].strip():
                    where.append('(title LIKE ? OR description LIKE ?)');pattern='%'+query['q'][0].strip()+'%';values.extend([pattern,pattern])
                sql='SELECT tasks.*,task_lists.name AS list_name,task_lists.kind AS list_kind FROM tasks LEFT JOIN task_lists ON tasks.list_id=task_lists.id'
                if where:sql+=' WHERE '+' AND '.join(where)
                sql+=' ORDER BY completed,due_date IS NULL,due_date,due_time IS NULL,due_time,CASE priority WHEN "urgent" THEN 0 WHEN "high" THEN 1 WHEN "medium" THEN 2 ELSE 3 END,created_at DESC'
                with connect_db() as db:rows=db.execute(sql,values).fetchall()
                return self.send_json({'tasks':[task_json(row) for row in rows]})
            if parsed.path == '/api/habits':
                day=query.get('date',[date.today().isoformat()])[0]
                if valid_iso_date(day) is None:return self.send_json({'error':'Data inválida.'},400)
                weekday=valid_iso_date(day).weekday()
                with connect_db() as db:
                    rows=db.execute('''SELECT h.*,l.name AS list_name,hl.completed AS done FROM study_habits h
                        LEFT JOIN task_lists l ON h.list_id=l.id LEFT JOIN habit_logs hl ON hl.habit_id=h.id AND hl.habit_date=? ORDER BY h.name''',(day,)).fetchall()
                habits=[]
                for row in rows:
                    item=dict(row);days=json.loads(item.pop('weekdays') or '[]');done=bool(item.pop('done'))
                    if weekday in days or done:item['weekdays']=days;item['completed']=done;habits.append(item)
                return self.send_json({'habits':habits,'date':day})
            if parsed.path == '/api/activities/active':
                with connect_db() as db:
                    rows = db.execute('SELECT * FROM study_activities WHERE started_at IS NOT NULL AND completed=0 ORDER BY started_at').fetchall()
                return self.send_json({'activities': [dict(row) for row in rows]})
            if parsed.path == '/api/desktop-notes':
                with connect_db() as db:
                    rows = db.execute('SELECT * FROM desktop_notes WHERE completed=0 ORDER BY remind_at IS NULL,remind_at,created_at DESC').fetchall()
                return self.send_json({'notes': [dict(row) for row in rows]})
            if parsed.path == '/api/desktop-notes/due':
                now = datetime.now().astimezone()
                now_text = now.isoformat(timespec='seconds')
                repeat_after = (now - timedelta(minutes=1)).isoformat(timespec='seconds')
                with connect_db() as db:
                    rows = db.execute('SELECT * FROM desktop_notes WHERE completed=0 AND remind_at IS NOT NULL AND remind_at<=? AND (alerted_at IS NULL OR alerted_at<=?) ORDER BY remind_at', (now_text, repeat_after)).fetchall()
                    for row in rows:
                        db.execute('UPDATE desktop_notes SET alerted_at=?,updated_at=CURRENT_TIMESTAMP WHERE id=?', (now_text, row['id']))
                return self.send_json({'notes': [dict(row) for row in rows]})
            if parsed.path == '/api/summary':
                start=query.get('start',[''])[0];end=query.get('end',[''])[0]
                if valid_iso_date(start) is None or valid_iso_date(end) is None or end<start or (valid_iso_date(end)-valid_iso_date(start)).days>370:return self.send_json({'error':'Período de resumo inválido.'},400)
                with connect_db() as db:
                    completed=db.execute('''SELECT COALESCE(l.name,'Sem curso vinculado') AS name,COUNT(*) AS count FROM tasks t
                        LEFT JOIN task_lists l ON t.list_id=l.id WHERE t.completed=1 AND substr(t.completed_at,1,10)>=? AND substr(t.completed_at,1,10)<=? GROUP BY name ORDER BY count DESC,name''',(start,end)).fetchall()
                    sessions=db.execute('''SELECT fs.*,COALESCE(fs.list_label,l.name,'Sem curso vinculado') AS name FROM focus_sessions fs
                        LEFT JOIN tasks t ON fs.task_id=t.id LEFT JOIN task_lists l ON t.list_id=l.id
                        WHERE substr(fs.started_at,1,10)>=? AND substr(fs.started_at,1,10)<=?''',(start,end)).fetchall()
                minutes={};now=datetime.now().astimezone()
                for session in sessions:
                    seconds=int(session['duration_seconds'] or 0)
                    if not session['ended_at']:
                        began=datetime.fromisoformat(session['started_at'].replace('Z','+00:00'))
                        if began.tzinfo is None:began=began.astimezone()
                        seconds+=max(0,int((now-began).total_seconds()))
                    minutes[session['name']]=minutes.get(session['name'],0)+seconds
                focus=[{'name':name,'minutes':round(seconds/60,1)} for name,seconds in sorted(minutes.items(),key=lambda pair:(-pair[1],pair[0]))]
                return self.send_json({'completed':[dict(row) for row in completed],'focus':focus,'total_completed':sum(row['count'] for row in completed),'total_focus_minutes':round(sum(minutes.values())/60,1),'start':start,'end':end})
            if parsed.path == '/api/reminders/due':
                now=datetime.now().astimezone();now_text=now.isoformat(timespec='seconds');due=[]
                with connect_db() as db:
                    rows=db.execute('SELECT * FROM tasks WHERE completed=0 AND reminder_minutes IS NOT NULL AND due_date IS NOT NULL AND due_time IS NOT NULL AND reminder_fired_at IS NULL').fetchall()
                    for row in rows:
                        local_due=datetime.fromisoformat(f"{row['due_date']}T{row['due_time']}").replace(tzinfo=now.tzinfo)
                        if local_due-timedelta(minutes=row['reminder_minutes'])<=now:
                            db.execute('UPDATE tasks SET reminder_fired_at=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(now_text,row['id']))
                            due.append(task_json(row))
                return self.send_json({'tasks':due})
            if parsed.path != '/api/state':
                return self.send_json({'error': 'Rota não encontrada.'}, 404)
            date_text = query.get('date', [''])[0]
            month = query.get('month', [''])[0]
            month_match = re.fullmatch(r'(\d{4})-(\d{2})', month)
            month_end = f"{month}-{calendar.monthrange(int(month_match.group(1)), int(month_match.group(2)))[1]:02d}" if month_match and 1 <= int(month_match.group(2)) <= 12 else ''
            start_text = query.get('start', [f'{month}-01' if month_match else ''])[0]
            end_text = query.get('end', [month_end])[0]
            if valid_iso_date(date_text) is None or valid_iso_date(start_text) is None or valid_iso_date(end_text) is None:
                return self.send_json({'error': 'Data inválida.'}, 400)
            with connect_db() as db:
                activities = [dict(row) for row in db.execute('SELECT * FROM study_activities WHERE study_date >= ? AND study_date <= ? ORDER BY created_at, id', (start_text, end_text))]
                for item in activities:
                    item['completed'] = bool(item['completed'])
                day = db.execute('SELECT * FROM study_days WHERE study_date = ?', (date_text,)).fetchone()
            result_day = dict(day) if day else {'study_date': date_text, 'notes': '', 'reminders': '[]'}
            result_day['reminders'] = json.loads(result_day['reminders'])
            return self.send_json({'activities': activities, 'day': result_day})
        except Exception as error:
            return self.send_json({'error': str(error)}, 500)

    def do_POST(self):
        try:
            body = self.read_json()
            if self.path == '/api/habits':
                name=str(body.get('name','')).strip();days=body.get('weekdays',list(range(7)));list_id=body.get('list_id') or None
                if not 1<=len(name)<=120 or not isinstance(days,list) or not days or any(not str(day).isdigit() or not 0<=int(day)<=6 for day in days):
                    return self.send_json({'error':'Informe um hábito e ao menos um dia válido da semana.'},400)
                with connect_db() as db:
                    cursor=db.execute('INSERT INTO study_habits(name,list_id,weekdays) VALUES(?,?,?)',(name,int(list_id) if list_id else None,json.dumps(sorted({int(day) for day in days}))))
                    row=db.execute('SELECT * FROM study_habits WHERE id=?',(cursor.lastrowid,)).fetchone()
                result=dict(row);result['weekdays']=json.loads(result['weekdays']);return self.send_json({'habit':result},201)
            if self.path == '/api/desktop-notes':
                title = str(body.get('title', '')).strip()
                message = str(body.get('message', '')).strip()[:2000]
                remind_at = body.get('remind_at') or None
                if not 1 <= len(title) <= 140:
                    return self.send_json({'error': 'Informe um título de até 140 caracteres.'}, 400)
                if remind_at:
                    try:
                        datetime.fromisoformat(remind_at)
                    except (TypeError, ValueError):
                        return self.send_json({'error': 'Confira a data e o horário do lembrete.'}, 400)
                with connect_db() as db:
                    cursor = db.execute('INSERT INTO desktop_notes(title,message,remind_at) VALUES(?,?,?)', (title, message, remind_at))
                    row = db.execute('SELECT * FROM desktop_notes WHERE id=?', (cursor.lastrowid,)).fetchone()
                return self.send_json({'note': dict(row)}, 201)
            habit_log=re.fullmatch(r'/api/habits/(\d+)/log',self.path)
            if habit_log:
                day=body.get('habit_date',date.today().isoformat())
                if valid_iso_date(day) is None:return self.send_json({'error':'Data inválida.'},400)
                with connect_db() as db:
                    if not db.execute('SELECT 1 FROM study_habits WHERE id=?',(int(habit_log.group(1)),)).fetchone():return self.send_json({'error':'Hábito não encontrado.'},404)
                    db.execute('''INSERT INTO habit_logs(habit_id,habit_date,completed,updated_at) VALUES(?,?,?,CURRENT_TIMESTAMP)
                        ON CONFLICT(habit_id,habit_date) DO UPDATE SET completed=excluded.completed,updated_at=CURRENT_TIMESTAMP''',(int(habit_log.group(1)),day,int(bool(body.get('completed')))))
                return self.send_json({'ok':True,'completed':bool(body.get('completed')),'habit_date':day})
            if self.path == '/api/lists':
                name=str(body.get('name','')).strip();kind=body.get('kind','list')
                if not 1<=len(name)<=80 or kind not in ('list','course'):
                    return self.send_json({'error':'Informe um nome de até 80 caracteres e um tipo válido.'},400)
                with connect_db() as db:
                    cursor=db.execute('INSERT INTO task_lists(name,kind) VALUES(?,?)',(name,kind));row=db.execute('SELECT * FROM task_lists WHERE id=?',(cursor.lastrowid,)).fetchone()
                return self.send_json({'list':dict(row)},201)
            if self.path == '/api/tasks':
                fields=parse_task_fields(body)
                with connect_db() as db:
                    if fields.get('list_id') is not None and not db.execute('SELECT 1 FROM task_lists WHERE id=?',(fields['list_id'],)).fetchone():
                        return self.send_json({'error':'Lista ou curso não encontrado.'},400)
                    values=dict(fields)
                    checklist=values.pop('checklist','[]');recurrence=values.pop('recurrence',None)
                    values['checklist']=checklist;values['recurrence']=recurrence
                    cols=','.join(values);marks=','.join(':'+key for key in values)
                    cursor=db.execute(f'INSERT INTO tasks({cols}) VALUES({marks})',values);task_id=cursor.lastrowid
                    if recurrence:db.execute('UPDATE tasks SET series_id=?,occurrence_date=due_date WHERE id=?',(task_id,task_id))
                    row=db.execute('SELECT tasks.*,task_lists.name AS list_name,task_lists.kind AS list_kind FROM tasks LEFT JOIN task_lists ON tasks.list_id=task_lists.id WHERE tasks.id=?',(task_id,)).fetchone()
                return self.send_json({'task':task_json(row)},201)
            if self.path == '/api/days':
                day = body.get('study_date', '')
                if valid_iso_date(day) is None:
                    return self.send_json({'error': 'Data inválida.'}, 400)
                reminders = body.get('reminders', [])
                if not isinstance(reminders, list):
                    return self.send_json({'error': 'Lista de lembretes inválida.'}, 400)
                with connect_db() as db:
                    db.execute('''INSERT INTO study_days(study_date, notes, reminders, updated_at) VALUES(?,?,?,CURRENT_TIMESTAMP)
                        ON CONFLICT(study_date) DO UPDATE SET notes=excluded.notes, reminders=excluded.reminders, updated_at=CURRENT_TIMESTAMP''',
                        (day, str(body.get('notes', '')), json.dumps(reminders, ensure_ascii=False)))
                    row = db.execute('SELECT * FROM study_days WHERE study_date=?', (day,)).fetchone()
                result = dict(row)
                result['reminders'] = json.loads(result['reminders'])
                return self.send_json(result)
            if self.path == '/api/activities':
                day, title = body.get('study_date', ''), str(body.get('title', '')).strip()
                category, target = body.get('category', 'study'), body.get('target_minutes') or None
                task_id = body.get('task_id') or None
                if valid_iso_date(day) is None or not 1 <= len(title) <= 70 or category not in ('study', 'exercise', 'other'):
                    return self.send_json({'error': 'Data, título ou categoria inválida.'}, 400)
                if target is not None and not 1 <= int(target) <= 120:
                    return self.send_json({'error': 'A meta deve ficar entre 1 e 600 minutos.'}, 400)
                with connect_db() as db:
                    if task_id is not None and not db.execute('SELECT 1 FROM tasks WHERE id=?',(int(task_id),)).fetchone():
                        return self.send_json({'error':'Tarefa vinculada não encontrada.'},400)
                    cursor = db.execute('INSERT INTO study_activities(study_date,title,category,target_minutes,task_id) VALUES(?,?,?,?,?)', (day, title, category, target, int(task_id) if task_id else None))
                    row = db.execute('SELECT * FROM study_activities WHERE id=?', (cursor.lastrowid,)).fetchone()
                result = dict(row)
                result['completed'] = bool(result['completed'])
                return self.send_json({'activity': result}, 201)
            if self.path == '/api/events':
                fields = parse_event_payload(body)
                with connect_db() as db:
                    conflicts = get_conflicts(db, fields['event_date'], fields['start_time'], fields['end_time'])
                    if conflicts and not body.get('allow_conflict'):
                        return self.send_json({'error': 'Este horário se sobrepõe a outro compromisso.', 'conflicts': conflicts}, 409)
                    cursor = db.execute('''INSERT INTO agenda_events(title,description,event_date,start_time,end_time,category,priority,color,recurrence,reminders)
                        VALUES(:title,:description,:event_date,:start_time,:end_time,:category,:priority,:color,:recurrence,:reminders)''', fields)
                    row = db.execute('SELECT * FROM agenda_events WHERE id=?', (cursor.lastrowid,)).fetchone()
                return self.send_json({'event': event_json(row, valid_iso_date(row['event_date']))}, 201)
            return self.send_json({'error': 'Rota não encontrada.'}, 404)
        except Exception as error:
            return self.send_json({'error': str(error)}, 400)

    def do_PATCH(self):
        activity_match = re.fullmatch(r'/api/activities/(\d+)', self.path)
        event_match = re.fullmatch(r'/api/events/(\d+)', self.path)
        task_match = re.fullmatch(r'/api/tasks/(\d+)', self.path)
        list_match = re.fullmatch(r'/api/lists/(\d+)', self.path)
        habit_match = re.fullmatch(r'/api/habits/(\d+)', self.path)
        desktop_note_match = re.fullmatch(r'/api/desktop-notes/(\d+)', self.path)
        try:
            body = self.read_json()
            if desktop_note_match:
                if not body or set(body) - {'title', 'message', 'remind_at', 'alerted_at', 'completed'}:
                    return self.send_json({'error': 'Alteração de bilhete inválida.'}, 400)
                fields = {}
                if 'title' in body:
                    title = str(body['title']).strip()
                    if not 1 <= len(title) <= 140:
                        return self.send_json({'error': 'Informe um título de até 140 caracteres.'}, 400)
                    fields['title'] = title
                if 'message' in body:
                    fields['message'] = str(body['message']).strip()[:2000]
                if 'remind_at' in body:
                    remind_at = body['remind_at'] or None
                    if remind_at:
                        try:
                            datetime.fromisoformat(remind_at)
                        except (TypeError, ValueError):
                            return self.send_json({'error': 'Confira a data e o horário do lembrete.'}, 400)
                    fields['remind_at'] = remind_at
                if 'alerted_at' in body:
                    fields['alerted_at'] = body['alerted_at'] or None
                if 'completed' in body:
                    fields['completed'] = int(bool(body['completed']))
                with connect_db() as db:
                    db.execute(f"UPDATE desktop_notes SET {', '.join(f'{key}=?' for key in fields)},updated_at=CURRENT_TIMESTAMP WHERE id=?", [*fields.values(), int(desktop_note_match.group(1))])
                    row = db.execute('SELECT * FROM desktop_notes WHERE id=?', (int(desktop_note_match.group(1)),)).fetchone()
                if row is None:
                    return self.send_json({'error': 'Bilhete não encontrado.'}, 404)
                return self.send_json({'note': dict(row)})
            if activity_match:
                allowed = {'elapsed_ms', 'started_at', 'first_started_at', 'completed'}
                if not body or any(key not in allowed for key in body):
                    return self.send_json({'error': 'Alteração inválida.'}, 400)
                fields, values = [], []
                for key, value in body.items():
                    fields.append(f'{key}=?')
                    values.append(int(bool(value)) if key == 'completed' else value)
                fields.append('updated_at=CURRENT_TIMESTAMP')
                values.append(int(activity_match.group(1)))
                with connect_db() as db:
                    current=db.execute('SELECT * FROM study_activities WHERE id=?',(activity_match.group(1),)).fetchone()
                    if current is None:return self.send_json({'error':'Atividade não encontrada.'},404)
                    starting='started_at' in body and body['started_at'] and not current['started_at']
                    stopping='started_at' in body and body['started_at'] is None and current['started_at']
                    if stopping and current['focus_session_id']:
                        ended=datetime.now().astimezone();started=datetime.fromisoformat(current['started_at'].replace('Z','+00:00'))
                        if started.tzinfo is None:started=started.astimezone()
                        seconds=max(0,int((ended-started).total_seconds()))
                        db.execute('UPDATE focus_sessions SET ended_at=?,duration_seconds=? WHERE id=? AND ended_at IS NULL',(ended.isoformat(timespec='seconds'),seconds,current['focus_session_id']))
                        db.execute('UPDATE study_activities SET focus_session_id=NULL WHERE id=?',(activity_match.group(1),))
                    cursor = db.execute(f"UPDATE study_activities SET {', '.join(fields)} WHERE id=?", values)
                    if starting:
                        started_at=str(body['started_at']);task_id=current['task_id']
                        task_row=db.execute('SELECT l.name FROM tasks t LEFT JOIN task_lists l ON t.list_id=l.id WHERE t.id=?',(task_id,)).fetchone() if task_id else None
                        list_label=task_row['name'] if task_row and task_row['name'] else None
                        session=db.execute('INSERT INTO focus_sessions(activity_id,task_id,started_at,list_label) VALUES(?,?,?,?)',(int(activity_match.group(1)),task_id,started_at,list_label))
                        db.execute('UPDATE study_activities SET focus_session_id=? WHERE id=?',(session.lastrowid,activity_match.group(1)))
                    row = db.execute('SELECT * FROM study_activities WHERE id=?', (activity_match.group(1),)).fetchone()
                if not cursor.rowcount or row is None:
                    return self.send_json({'error': 'Atividade não encontrada.'}, 404)
                result = dict(row)
                result['completed'] = bool(result['completed'])
                return self.send_json({'activity': result})
            if habit_match:
                if not body or set(body)-{'name','list_id','weekdays'}:return self.send_json({'error':'Alteração de hábito inválida.'},400)
                fields={}
                if 'name' in body:
                    name=str(body['name']).strip()
                    if not 1<=len(name)<=120:return self.send_json({'error':'Nome de hábito inválido.'},400)
                    fields['name']=name
                if 'list_id' in body:
                    value=body['list_id'];fields['list_id']=int(value) if value not in (None,'') else None
                if 'weekdays' in body:
                    days=body['weekdays']
                    if not isinstance(days,list) or not days or any(not str(day).isdigit() or not 0<=int(day)<=6 for day in days):return self.send_json({'error':'Selecione ao menos um dia.'},400)
                    fields['weekdays']=json.dumps(sorted({int(day) for day in days}))
                with connect_db() as db:
                    db.execute(f"UPDATE study_habits SET {', '.join(f'{key}=?' for key in fields)},updated_at=CURRENT_TIMESTAMP WHERE id=?",[*fields.values(),int(habit_match.group(1))])
                    row=db.execute('SELECT * FROM study_habits WHERE id=?',(int(habit_match.group(1)),)).fetchone()
                if row is None:return self.send_json({'error':'Hábito não encontrado.'},404)
                result=dict(row);result['weekdays']=json.loads(result['weekdays']);return self.send_json({'habit':result})
            if list_match:
                if not body or set(body)-{'name','kind'}:return self.send_json({'error':'Alteração de lista inválida.'},400)
                fields={}
                if 'name' in body:
                    name=str(body['name']).strip()
                    if not 1<=len(name)<=80:return self.send_json({'error':'Nome inválido.'},400)
                    fields['name']=name
                if 'kind' in body:
                    if body['kind'] not in ('list','course'):return self.send_json({'error':'Tipo inválido.'},400)
                    fields['kind']=body['kind']
                with connect_db() as db:
                    db.execute(f"UPDATE task_lists SET {', '.join(f'{key}=?' for key in fields)},updated_at=CURRENT_TIMESTAMP WHERE id=?",[*fields.values(),int(list_match.group(1))])
                    row=db.execute('SELECT * FROM task_lists WHERE id=?',(int(list_match.group(1)),)).fetchone()
                if row is None:return self.send_json({'error':'Lista não encontrada.'},404)
                return self.send_json({'list':dict(row)})
            if task_match:
                scope=body.pop('scope','one')
                if scope not in ('one','future'):return self.send_json({'error':'Escopo de edição inválido.'},400)
                with connect_db() as db:
                    current_row=db.execute('SELECT * FROM tasks WHERE id=?',(int(task_match.group(1)),)).fetchone()
                    if current_row is None:return self.send_json({'error':'Tarefa não encontrada.'},404)
                    current=dict(current_row);fields=parse_task_fields(body,current)
                    if 'completed' in body:
                        fields['completed']=int(bool(body['completed']))
                        fields['completed_at']=datetime.now().astimezone().isoformat(timespec='seconds') if body['completed'] else None
                    if not fields:return self.send_json({'error':'Nenhuma alteração informada.'},400)
                    old_due=current['due_date'];completed_now=bool(fields.get('completed')) and not current['completed']
                    if 'due_date' in fields or 'due_time' in fields:fields['reminder_fired_at']=None
                    is_future=scope=='future' and current['series_id'] is not None
                    rows=db.execute('SELECT id,due_date FROM tasks WHERE series_id=? AND due_date>=?',(current['series_id'],old_due or '')).fetchall() if is_future else [{'id':current['id'],'due_date':current['due_date']}]
                    old_date=valid_iso_date(old_due);new_date=valid_iso_date(fields.get('due_date',old_due))
                    delta=(new_date-old_date).days if is_future and old_date and new_date and 'due_date' in fields else 0
                    for target in rows:
                        update=dict(fields)
                        target_date=valid_iso_date(target['due_date'])
                        if delta and target_date:
                            shifted=(target_date+timedelta(days=delta)).isoformat();update['due_date']=shifted;update['occurrence_date']=shifted
                        elif 'due_date' in fields and current['series_id']:
                            update['occurrence_date']=fields['due_date']
                        if 'recurrence' in update and update['recurrence']:
                            rule=json.loads(update['recurrence']);rule['anchor_date']=update.get('due_date',target['due_date']) or rule.get('anchor_date');update['recurrence']=json.dumps(rule,ensure_ascii=False)
                        clause=', '.join(f'{key}=?' for key in update)
                        db.execute(f'UPDATE tasks SET {clause},updated_at=CURRENT_TIMESTAMP WHERE id=?',[*update.values(),target['id']])
                    rule_raw=fields.get('recurrence',current['recurrence'])
                    if completed_now and rule_raw:
                        rule=json.loads(rule_raw);effective_due=fields.get('due_date',old_due);next_date=next_task_occurrence(effective_due,rule)
                        series=current['series_id'] or current['id']
                        if next_date and not db.execute('SELECT 1 FROM tasks WHERE series_id=? AND occurrence_date=?',(series,next_date)).fetchone():
                            checklist_value=fields.get('checklist',current['checklist']);checklist_items=json.loads(checklist_value) if isinstance(checklist_value,str) else checklist_value
                            checklist=json.dumps([{'text':item['text'],'done':False} for item in checklist_items],ensure_ascii=False)
                            task_values={key:fields.get(key,current[key]) for key in ('title','description','list_id','due_time','priority','reminder_minutes')}
                            task_values.update({'due_date':next_date,'checklist':checklist,'recurrence':rule_raw,'series_id':series,'occurrence_date':next_date})
                            columns=','.join(task_values);marks=','.join(':'+key for key in task_values)
                            db.execute(f'INSERT INTO tasks({columns}) VALUES({marks})',task_values)
                    row=db.execute('SELECT tasks.*,task_lists.name AS list_name,task_lists.kind AS list_kind FROM tasks LEFT JOIN task_lists ON tasks.list_id=task_lists.id WHERE tasks.id=?',(current['id'],)).fetchone()
                    next_row=None
                    if rule_raw:
                        next_row=db.execute('SELECT tasks.*,task_lists.name AS list_name,task_lists.kind AS list_kind FROM tasks LEFT JOIN task_lists ON tasks.list_id=task_lists.id WHERE tasks.series_id=? AND tasks.completed=0 ORDER BY tasks.due_date LIMIT 1',(current['series_id'] or current['id'],)).fetchone()
                return self.send_json({'task':task_json(row),'next_task':task_json(next_row) if next_row else None})
            if event_match:
                fields = parse_event_payload(body)
                event_id = int(event_match.group(1))
                with connect_db() as db:
                    conflicts = get_conflicts(db, fields['event_date'], fields['start_time'], fields['end_time'], event_id)
                    if conflicts and not body.get('allow_conflict'):
                        return self.send_json({'error': 'Este horário se sobrepõe a outro compromisso.', 'conflicts': conflicts}, 409)
                    db.execute('''UPDATE agenda_events SET title=:title,description=:description,event_date=:event_date,start_time=:start_time,
                        end_time=:end_time,category=:category,priority=:priority,color=:color,recurrence=:recurrence,reminders=:reminders,
                        updated_at=CURRENT_TIMESTAMP WHERE id=:id''', {**fields, 'id': event_id})
                    row = db.execute('SELECT * FROM agenda_events WHERE id=?', (event_id,)).fetchone()
                if row is None:
                    return self.send_json({'error': 'Compromisso não encontrado.'}, 404)
                return self.send_json({'event': event_json(row, valid_iso_date(row['event_date']))})
            return self.send_json({'error': 'Rota não encontrada.'}, 404)
        except Exception as error:
            return self.send_json({'error': str(error)}, 400)

    def do_DELETE(self):
        parsed=urlparse(self.path)
        list_match=re.fullmatch(r'/api/lists/(\d+)',parsed.path)
        task_match=re.fullmatch(r'/api/tasks/(\d+)',parsed.path)
        habit_match=re.fullmatch(r'/api/habits/(\d+)',parsed.path)
        desktop_note_match=re.fullmatch(r'/api/desktop-notes/(\d+)',parsed.path)
        if desktop_note_match:
            with connect_db() as db:
                deleted = db.execute('DELETE FROM desktop_notes WHERE id=?', (int(desktop_note_match.group(1)),))
            if not deleted.rowcount:
                return self.send_json({'error': 'Bilhete não encontrado.'}, 404)
            return self.send_json({'ok': True})
        if habit_match:
            with connect_db() as db:deleted=db.execute('DELETE FROM study_habits WHERE id=?',(int(habit_match.group(1)),))
            if not deleted.rowcount:return self.send_json({'error':'Hábito não encontrado.'},404)
            return self.send_json({'ok':True})
        if list_match:
            with connect_db() as db:
                affected=db.execute('UPDATE tasks SET list_id=NULL,updated_at=CURRENT_TIMESTAMP WHERE list_id=?',(int(list_match.group(1)),)).rowcount
                deleted=db.execute('DELETE FROM task_lists WHERE id=?',(int(list_match.group(1)),))
            if not deleted.rowcount:return self.send_json({'error':'Lista não encontrada.'},404)
            return self.send_json({'ok':True,'unassigned':affected})
        if task_match:
            scope=parse_qs(parsed.query).get('scope',['one'])[0]
            with connect_db() as db:
                row=db.execute('SELECT * FROM tasks WHERE id=?',(int(task_match.group(1)),)).fetchone()
                if row is None:return self.send_json({'error':'Tarefa não encontrada.'},404)
                if scope=='future' and row['series_id']:
                    deleted=db.execute('DELETE FROM tasks WHERE series_id=? AND due_date>=?',(row['series_id'],row['due_date'] or ''))
                else:deleted=db.execute('DELETE FROM tasks WHERE id=?',(row['id'],))
            return self.send_json({'ok':True,'deleted':deleted.rowcount})
        match = re.fullmatch(r'/api/(activities|events)/(\d+)', parsed.path)
        if not match:
            return self.send_json({'error': 'Rota não encontrada.'}, 404)
        table = 'study_activities' if match.group(1) == 'activities' else 'agenda_events'
        with connect_db() as db:
            cursor = db.execute(f'DELETE FROM {table} WHERE id=?', (int(match.group(2)),))
        if not cursor.rowcount:
            return self.send_json({'error': 'Registro não encontrado.'}, 404)
        return self.send_json({'ok': True})


def main():
    log_startup('Entrou na rotina principal.')
    if not acquire_single_instance():
        return
    try:
        log_startup('Iniciando o banco de dados SQLite local.')
        initialize_db()
        log_startup('Banco de dados pronto.')
        log_startup('Iniciando interface nativa do Windows com Tk e acesso SQLite no próprio processo.')
        from native_ui import launch
        launch(AppHandler)
        log_startup('Janela nativa encerrada normalmente.')
    except Exception as error:
        details = traceback.format_exc()
        log_startup('Falha ao iniciar o aplicativo:\n' + details)
        message = ('Não foi possível abrir o Meu Ritmo.\n\n' + f'{error}\n\nConsulte dados\\startup.log para ver os detalhes.')
        ctypes.windll.user32.MessageBoxW(0, message, 'Meu Ritmo', 0x10)


if __name__ == '__main__':
    main()







