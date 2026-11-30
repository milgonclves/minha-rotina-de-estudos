"""Tk/ttk native desktop UI. No browser engine or WebView2 is used."""
import calendar
import json
import tkinter as tk
from datetime import date, datetime, timedelta, timezone
from tkinter import colorchooser, messagebox, simpledialog, ttk
from urllib.parse import urlencode

BG = '#f2f5f8'
GREEN = '#2f6f62'
INK = '#233244'


class ApiError(Exception):
    pass


class InProcessRequest:
    """Request adapter used to reuse the existing API handlers without sockets."""
    def __init__(self, path, body=None):
        self.path = path
        self.body = body or {}
        self.status = None
        self.result = None

    def read_json(self):
        return self.body

    def send_json(self, payload, status=200):
        self.result = payload
        self.status = status


def dispatch_local_api(handler_class, method, path, body=None):
    request = InProcessRequest(path, body)
    handler = getattr(handler_class, f'do_{method.upper()}', None)
    if handler is None:
        raise ApiError(f'Operação local inválida: {method}.')
    handler(request)
    if request.result is None:
        raise ApiError('A operação local terminou sem resposta.')
    if (request.status or 200) >= 400:
        raise ApiError(request.result.get('error', 'Não foi possível concluir a operação.'))
    return request.result


def parse_desktop_reminder(date_text, time_text, today=None):
    today = today or date.today()
    entered_date = (date_text or '').strip()
    entered_time = (time_text or '').strip()
    if not entered_time and (not entered_date or entered_date == today.strftime('%d/%m/%Y')):
        return None
    if not entered_date:
        raise ValueError('Informe a data do lembrete no formato dd/mm/aaaa.')
    try:
        remind_day = datetime.strptime(entered_date, '%d/%m/%Y').date()
    except ValueError:
        try:
            remind_day = date.fromisoformat(entered_date)
        except ValueError as error:
            raise ValueError('Data inválida. Use dd/mm/aaaa, por exemplo 30/11/2026.') from error
    if not entered_time:
        if remind_day == today:
            return None
        raise ValueError('Informe também o horário ou mantenha a data de hoje para deixar sem horário.')
    try:
        remind_clock = datetime.strptime(entered_time, '%H:%M').time()
    except ValueError as error:
        raise ValueError('Horário inválido. Use horas e minutos, por exemplo 18:00.') from error
    due = datetime.combine(remind_day, remind_clock).astimezone()
    return due.isoformat(timespec='seconds')


class NativePlanner:
    def __init__(self, handler_class):
        self.handler_class = handler_class
        self.root = tk.Tk()
        self.root.title('Meu Ritmo — Rotina de Estudos')
        self.root.geometry('1180x790')
        self.root.minsize(970, 640)
        self.root.configure(bg=BG)
        self.root.option_add('*Font', ('Segoe UI', 10))
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.selected = date.today()
        self.month = self.selected.replace(day=1)
        self.lists = []
        self.day_records = {}
        self.task_records = {}
        self.habit_records = {}
        self.note_windows = {}
        self.desktop_note_records = {}
        self.note_manager_refresh = None
        self._style()
        self._build()
        self.load_lists()
        self.refresh_all()
        self.root.after(1500, self.poll_reminders)
        self.root.after(900, self.show_pending_notes)
        self.root.after(1000, self.update_clock)

    def _style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use('clam')
        except tk.TclError:
            pass
        style.configure('TFrame', background=BG)
        style.configure('TLabel', background=BG, foreground=INK)
        style.configure('Title.TLabel', font=('Segoe UI Semibold', 22), foreground=INK)
        style.configure('Header.TLabel', font=('Segoe UI Semibold', 14), foreground=INK)
        style.configure('TButton', padding=(9, 6))
        style.configure('Accent.TButton', background=GREEN, foreground='white', padding=(11, 7))
        style.map('Accent.TButton', background=[('active', '#24594f')])
        style.configure('TNotebook', background=BG, borderwidth=0)
        style.configure('TNotebook.Tab', padding=(15, 9), font=('Segoe UI Semibold', 10))
        style.map('TNotebook.Tab', background=[('selected', 'white')], foreground=[('selected', GREEN)])
        style.configure('Treeview', rowheight=30, background='white', fieldbackground='white', foreground=INK)
        style.configure('Treeview.Heading', font=('Segoe UI Semibold', 9), background='#e9eef2')

    def api(self, path, method='GET', body=None):
        return dispatch_local_api(self.handler_class, method, path, body)

    def safe(self, callback):
        try:
            return callback()
        except (ApiError, ValueError, KeyError) as error:
            messagebox.showerror('Meu Ritmo', str(error), parent=self.root)
            return None

    def _build(self):
        header = ttk.Frame(self.root, padding=(22, 15, 22, 8))
        header.pack(fill='x')
        ttk.Label(header, text='Meu Ritmo', style='Title.TLabel').pack(side='left')
        ttk.Label(header, text='  •  Seus estudos, organizados neste computador').pack(side='left', pady=(9, 0))
        ttk.Button(header, text='Meus bilhetes', command=self.manage_desktop_notes).pack(side='right', padx=4)
        ttk.Button(header, text='+ Bilhete importante', style='Accent.TButton', command=self.desktop_note_dialog).pack(side='right', padx=4)
        self.clock_label = ttk.Label(header, text='')
        self.clock_label.pack(side='right', pady=(9, 0))
        self.tabs = ttk.Notebook(self.root, padding=12)
        self.tabs.pack(fill='both', expand=True, padx=8, pady=(0, 10))
        self.agenda = ttk.Frame(self.tabs, padding=12)
        self.tasks = ttk.Frame(self.tabs, padding=12)
        self.habits = ttk.Frame(self.tabs, padding=12)
        self.summary = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(self.agenda, text='Agenda')
        self.tabs.add(self.tasks, text='Tarefas')
        self.tabs.add(self.habits, text='Hábitos')
        self.tabs.add(self.summary, text='Resumo semanal')
        self.tabs.bind('<<NotebookTabChanged>>', self._tab_change)
        self._build_agenda()
        self._build_tasks()
        self._build_habits()
        self._build_summary()

    def _build_agenda(self):
        top = ttk.Frame(self.agenda)
        top.pack(fill='x', pady=(0, 10))
        ttk.Label(top, text='Agenda', style='Header.TLabel').pack(side='left')
        ttk.Button(top, text='‹', width=3, command=lambda: self.move_month(-1)).pack(side='left', padx=(16, 2))
        self.month_text = ttk.Label(top, text='', style='Header.TLabel')
        self.month_text.pack(side='left', padx=7)
        ttk.Button(top, text='Hoje', command=self.go_today).pack(side='left')
        ttk.Button(top, text='›', width=3, command=lambda: self.move_month(1)).pack(side='left', padx=2)
        self.agenda_view = tk.StringVar(value='Mês')
        view = ttk.Combobox(top, textvariable=self.agenda_view, values=('Dia', 'Semana', 'Mês', 'Ano'), state='readonly', width=9)
        view.pack(side='left', padx=7)
        view.bind('<<ComboboxSelected>>', lambda _e: self.safe(self.refresh_agenda))
        ttk.Button(top, text='+ Compromisso', style='Accent.TButton', command=self.event_dialog).pack(side='right')
        pane = ttk.Panedwindow(self.agenda, orient='horizontal')
        pane.pack(fill='both', expand=True)
        left = ttk.Frame(pane, padding=9)
        right = ttk.Frame(pane, padding=9)
        pane.add(left, weight=1)
        pane.add(right, weight=2)
        for col, label in enumerate(('Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom')):
            ttk.Label(left, text=label, anchor='center').grid(row=0, column=col, sticky='ew', pady=(2, 6))
            left.grid_columnconfigure(col, weight=1)
        self.day_buttons = []
        self.month_grid = ttk.Frame(left)
        self.month_grid.grid(row=1, column=0, columnspan=7, sticky='nsew')
        for row in range(6):
            self.month_grid.grid_rowconfigure(row, weight=1)
            for col in range(7):
                button = ttk.Button(self.month_grid, text='', width=7,
                                    command=lambda r=row, c=col: self.select_calendar_day(r, c))
                button.grid(row=row, column=col, sticky='nsew', padx=2, pady=2)
                self.day_buttons.append(button)
        right_head = ttk.Frame(right)
        right_head.pack(fill='x', pady=(0, 7))
        self.day_title = ttk.Label(right_head, text='', style='Header.TLabel')
        self.day_title.pack(side='left')
        ttk.Button(right_head, text='+ Tarefa', command=lambda: self.task_dialog()).pack(side='right', padx=3)
        ttk.Button(right_head, text='+ Atividade', command=self.activity_dialog).pack(side='right', padx=3)
        self.day_tree = ttk.Treeview(right, columns=('date', 'time', 'type', 'title', 'course'), show='headings', height=9)
        for col, label, width in (('date', 'Data', 90), ('time', 'Horário', 75), ('type', 'Tipo', 90), ('title', 'Atividade / tarefa', 270), ('course', 'Curso / lista', 115)):
            self.day_tree.heading(col, text=label)
            self.day_tree.column(col, width=width, anchor='w')
        self.day_tree.pack(fill='both', expand=True)
        self.day_tree.bind('<Double-1>', lambda _e: self.edit_day_selection())
        actions = ttk.Frame(right)
        actions.pack(fill='x', pady=(6, 8))
        ttk.Button(actions, text='Editar', command=self.edit_day_selection).pack(side='left')
        ttk.Button(actions, text='Iniciar / pausar', command=self.toggle_day_activity).pack(side='left', padx=4)
        ttk.Button(actions, text='Concluir', command=self.complete_day_selection).pack(side='left')
        ttk.Button(actions, text='Excluir', command=self.delete_day_selection).pack(side='right')
        ttk.Label(right, text='Anotações e lembretes do dia').pack(anchor='w')
        self.notes = tk.Text(right, height=4, wrap='word', relief='solid', borderwidth=1, undo=True)
        self.notes.pack(fill='x', pady=4)
        ttk.Label(right, text='Lembretes (um por linha)').pack(anchor='w')
        self.reminder_text = tk.Text(right, height=2, wrap='word', relief='solid', borderwidth=1, undo=True)
        self.reminder_text.pack(fill='x', pady=4)
        notes_row = ttk.Frame(right)
        notes_row.pack(fill='x')
        ttk.Label(notes_row, text='Salvo no SQLite local').pack(side='left')
        ttk.Button(notes_row, text='Salvar', command=self.save_notes).pack(side='right')

    def _build_tasks(self):
        top = ttk.Frame(self.tasks)
        top.pack(fill='x', pady=(0, 10))
        ttk.Label(top, text='Tarefas', style='Header.TLabel').pack(side='left')
        ttk.Button(top, text='Gerenciar cursos/listas', command=self.manage_lists).pack(side='right')
        ttk.Button(top, text='+ Nova tarefa', style='Accent.TButton', command=lambda: self.task_dialog()).pack(side='right', padx=6)
        filters = ttk.Frame(self.tasks)
        filters.pack(fill='x', pady=(0, 8))
        ttk.Label(filters, text='Visualização').pack(side='left')
        self.task_view_values = {'Hoje': 'today', 'Próximos 7 dias': 'next7', 'Caixa de entrada': 'inbox', 'Atrasadas': 'overdue', 'Concluídas': 'completed', 'Todas': 'all'}
        self.task_view = tk.StringVar(value='Hoje')
        views = tuple(self.task_view_values)
        ttk.Combobox(filters, textvariable=self.task_view, values=views, state='readonly', width=14).pack(side='left', padx=(4, 12))
        self.task_view.trace_add('write', lambda *_: self.refresh_tasks())
        ttk.Label(filters, text='Curso/lista').pack(side='left')
        self.list_filter = ttk.Combobox(filters, state='readonly', width=19)
        self.list_filter.pack(side='left', padx=4)
        self.list_filter.bind('<<ComboboxSelected>>', lambda _e: self.refresh_tasks())
        ttk.Label(filters, text='Prioridade').pack(side='left', padx=(7, 3))
        self.priority_filter = tk.StringVar(value='Todas')
        ttk.Combobox(filters, textvariable=self.priority_filter, values=('Todas', 'Baixa', 'Média', 'Alta', 'Urgente'), state='readonly', width=11).pack(side='left')
        self.priority_filter.trace_add('write', lambda *_: self.refresh_tasks())
        ttk.Label(filters, text='Buscar').pack(side='left', padx=(8, 3))
        self.search_text = tk.StringVar()
        entry = ttk.Entry(filters, textvariable=self.search_text, width=22)
        entry.pack(side='left')
        entry.bind('<Return>', lambda _e: self.refresh_tasks())
        ttk.Button(filters, text='Filtrar', command=self.refresh_tasks).pack(side='left', padx=4)
        self.task_tree = ttk.Treeview(self.tasks, columns=('date', 'title', 'course', 'priority', 'state'), show='headings')
        for col, label, width in (('date', 'Data e hora', 145), ('title', 'Tarefa', 400), ('course', 'Curso / lista', 190), ('priority', 'Prioridade', 95), ('state', 'Estado', 90)):
            self.task_tree.heading(col, text=label)
            self.task_tree.column(col, width=width, anchor='w')
        self.task_tree.pack(fill='both', expand=True)
        self.task_tree.bind('<Double-1>', lambda _e: self.edit_task_selection())
        row = ttk.Frame(self.tasks)
        row.pack(fill='x', pady=(7, 0))
        ttk.Button(row, text='Editar', command=self.edit_task_selection).pack(side='left')
        ttk.Button(row, text='Concluir / reabrir', command=self.toggle_task_selection).pack(side='left', padx=4)
        ttk.Button(row, text='Iniciar cronômetro', command=self.focus_task_selection).pack(side='left')
        ttk.Button(row, text='Excluir', command=self.delete_task_selection).pack(side='right')

    def _build_habits(self):
        top = ttk.Frame(self.habits)
        top.pack(fill='x', pady=(0, 10))
        ttk.Label(top, text='Hábitos de estudo', style='Header.TLabel').pack(side='left')
        ttk.Button(top, text='+ Novo hábito', style='Accent.TButton', command=self.habit_dialog).pack(side='right')
        row = ttk.Frame(self.habits)
        row.pack(fill='x', pady=(0, 8))
        ttk.Label(row, text='Data (AAAA-MM-DD)').pack(side='left')
        self.habit_date = tk.StringVar(value=date.today().isoformat())
        ttk.Entry(row, textvariable=self.habit_date, width=14).pack(side='left', padx=5)
        ttk.Button(row, text='Carregar', command=self.refresh_habits).pack(side='left')
        self.habit_tree = ttk.Treeview(self.habits, columns=('done', 'name', 'course', 'days'), show='headings')
        for col, label, width in (('done', 'Feito', 70), ('name', 'Hábito', 350), ('course', 'Curso / lista', 210), ('days', 'Dias programados', 280)):
            self.habit_tree.heading(col, text=label)
            self.habit_tree.column(col, width=width, anchor='w')
        self.habit_tree.pack(fill='both', expand=True)
        self.habit_tree.bind('<Double-1>', lambda _e: self.toggle_habit_selection())
        row = ttk.Frame(self.habits)
        row.pack(fill='x', pady=(7, 0))
        ttk.Button(row, text='Marcar / desmarcar', command=self.toggle_habit_selection).pack(side='left')
        ttk.Button(row, text='Editar', command=self.edit_habit_selection).pack(side='left', padx=5)
        ttk.Button(row, text='Excluir', command=self.delete_habit_selection).pack(side='right')

    def _build_summary(self):
        row = ttk.Frame(self.summary)
        row.pack(fill='x', pady=(0, 10))
        ttk.Label(row, text='Resumo semanal', style='Header.TLabel').pack(side='left')
        monday = date.today() - timedelta(days=date.today().weekday())
        self.summary_date = tk.StringVar(value=monday.isoformat())
        ttk.Label(row, text='Início da semana').pack(side='left', padx=(18, 4))
        ttk.Entry(row, textvariable=self.summary_date, width=14).pack(side='left')
        ttk.Button(row, text='Atualizar', command=self.refresh_summary).pack(side='left', padx=5)
        self.summary_total = ttk.Label(self.summary, text='', style='Header.TLabel')
        self.summary_total.pack(anchor='w', pady=(0, 12))
        pane = ttk.Panedwindow(self.summary, orient='horizontal')
        pane.pack(fill='both', expand=True)
        left, right = ttk.Frame(pane, padding=8), ttk.Frame(pane, padding=8)
        pane.add(left, weight=1)
        pane.add(right, weight=1)
        ttk.Label(left, text='Tarefas concluídas por curso', style='Header.TLabel').pack(anchor='w', pady=(3, 8))
        ttk.Label(right, text='Tempo de foco por curso', style='Header.TLabel').pack(anchor='w', pady=(3, 8))
        self.sum_tasks = ttk.Treeview(left, columns=('name', 'count'), show='headings')
        self.sum_tasks.heading('name', text='Curso / lista')
        self.sum_tasks.heading('count', text='Tarefas')
        self.sum_tasks.pack(fill='both', expand=True)
        self.sum_focus = ttk.Treeview(right, columns=('name', 'minutes'), show='headings')
        self.sum_focus.heading('name', text='Curso / lista')
        self.sum_focus.heading('minutes', text='Minutos')
        self.sum_focus.pack(fill='both', expand=True)

    def _tab_change(self, _event=None):
        tab = self.tabs.index(self.tabs.select())
        if tab == 0:
            self.safe(self.refresh_agenda)
        elif tab == 1:
            self.safe(self.refresh_tasks)
        elif tab == 2:
            self.safe(self.refresh_habits)
        else:
            self.safe(self.refresh_summary)

    def _clear_tree(self, tree):
        for item in tree.get_children():
            tree.delete(item)

    def _month_range(self):
        start = self.month.replace(day=1)
        end = self.month.replace(day=calendar.monthrange(self.month.year, self.month.month)[1])
        return start, end

    def refresh_all(self):
        self.safe(self.refresh_agenda)
        self.safe(self.refresh_tasks)
        self.safe(self.refresh_habits)
        self.safe(self.refresh_summary)

    def refresh_agenda(self):
        months = ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro')
        view = self.agenda_view.get() if hasattr(self, 'agenda_view') else 'Mês'
        if view == 'Dia':
            start = end = self.selected
            period_label = f'{self.selected.day} de {months[self.selected.month - 1]} de {self.selected.year}'
        elif view == 'Semana':
            start = self.selected - timedelta(days=self.selected.weekday())
            end = start + timedelta(days=6)
            period_label = f'{start.day}–{end.day} de {months[start.month - 1]} de {start.year}'
        elif view == 'Ano':
            start, end = date(self.selected.year, 1, 1), date(self.selected.year, 12, 31)
            period_label = str(self.selected.year)
        else:
            start, end = self._month_range()
            period_label = f'{months[self.month.month - 1].capitalize()} {self.month.year}'
        self.month_text.configure(text=period_label)
        events = self.api(f'/api/events?{urlencode({"start": start.isoformat(), "end": end.isoformat()})}')['events']
        tasks = self.api(f'/api/tasks?{urlencode({"view": "range", "start": start.isoformat(), "end": end.isoformat()})}')['tasks']
        state = self.api(f'/api/state?{urlencode({"date": self.selected.isoformat(), "start": start.isoformat(), "end": end.isoformat()})}')
        self.calendar_events, self.calendar_tasks = events, tasks
        counts = {}
        for item in events:
            counts[item['occurrence_date']] = counts.get(item['occurrence_date'], 0) + 1
        for item in tasks:
            if item.get('due_date'):
                counts[item['due_date']] = counts.get(item['due_date'], 0) + 1
        for item in state['activities']:
            if item.get('study_date'):
                counts[item['study_date']] = counts.get(item['study_date'], 0) + 1
        weeks = calendar.Calendar(firstweekday=0).monthdayscalendar(self.month.year, self.month.month)
        weeks += [[0] * 7] * (6 - len(weeks))
        for index, button in enumerate(self.day_buttons):
            row, col = divmod(index, 7)
            number = weeks[row][col]
            if not number:
                button.configure(text='', state='disabled', style='TButton')
                continue
            day = date(self.month.year, self.month.month, number)
            count = counts.get(day.isoformat(), 0)
            label = f'{number}\n● {count}' if count else str(number)
            style = 'Accent.TButton' if day == self.selected else 'TButton'
            button.configure(text=label, state='normal', style=style)
        self._fill_day(state, events, tasks)

    def select_calendar_day(self, row, col):
        weeks = calendar.Calendar(firstweekday=0).monthdayscalendar(self.month.year, self.month.month)
        weeks += [[0] * 7] * (6 - len(weeks))
        number = weeks[row][col]
        if number:
            self.selected = date(self.month.year, self.month.month, number)
            self.refresh_agenda()

    def move_month(self, amount):
        view = self.agenda_view.get()
        if view == 'Dia':
            self.selected += timedelta(days=amount)
        elif view == 'Semana':
            self.selected += timedelta(days=7 * amount)
        elif view == 'Ano':
            self.selected = self.selected.replace(year=self.selected.year + amount)
        else:
            index = self.month.year * 12 + self.month.month - 1 + amount
            self.month = date(index // 12, index % 12 + 1, 1)
            self.selected = self.month.replace(day=min(self.selected.day, calendar.monthrange(self.month.year, self.month.month)[1]))
        self.month = self.selected.replace(day=1)
        self.safe(self.refresh_agenda)

    def go_today(self):
        self.selected = date.today()
        self.month = self.selected.replace(day=1)
        self.safe(self.refresh_agenda)

    def _fill_day(self, state, events, tasks):
        weekdays = ('segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira', 'sexta-feira', 'sábado', 'domingo')
        months = ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro')
        view = self.agenda_view.get()
        if view == 'Semana':
            first = self.selected - timedelta(days=self.selected.weekday())
            self.day_title.configure(text=f'Semana de {first.day} de {months[first.month - 1]}')
        elif view == 'Ano':
            self.day_title.configure(text=f'Agenda de {self.selected.year}')
        else:
            self.day_title.configure(text=f'{weekdays[self.selected.weekday()].capitalize()}, {self.selected.day} de {months[self.selected.month - 1]} de {self.selected.year}')
        self._clear_tree(self.day_tree)
        self.day_records.clear()
        day_key = self.selected.isoformat()
        show_period = view in ('Semana', 'Ano')
        def visible(iso_day):
            return bool(iso_day) and (show_period or iso_day == day_key)
        records = []
        for event in events:
            if visible(event['occurrence_date']):
                records.append((event['occurrence_date'], event.get('start_time') or '', 'Compromisso', event['title'], '', 'event', event))
        for task in tasks:
            if visible(task.get('due_date')):
                records.append((task['due_date'], task.get('due_time') or '', 'Tarefa', task['title'], task.get('list_name') or '', 'task', task))
        for activity in state['activities']:
            if visible(activity.get('study_date')):
                stamp = activity.get('first_started_at') or activity.get('started_at') or activity.get('created_at') or ''
                time_text = self.activity_time(stamp)
                records.append((activity['study_date'], time_text, 'Atividade', activity['title'], '', 'activity', activity))
        records.sort(key=lambda item: (item[0], item[1] or '99:99', item[3].casefold()))
        for index, (iso_day, when, kind, title, course, record_type, record) in enumerate(records):
            iid = str(index)
            self.day_records[iid] = (record_type, record)
            display_day = date.fromisoformat(iso_day).strftime('%d/%m') if show_period else ''
            self.day_tree.insert('', 'end', iid=iid, values=(display_day, when or '—', kind, title, course))
        self.notes.delete('1.0', 'end')
        self.notes.insert('1.0', state['day'].get('notes', '') or '')
        self.reminder_text.delete('1.0', 'end')
        reminders = state['day'].get('reminders') or []
        if isinstance(reminders, list):
            self.reminder_text.insert('1.0', '\n'.join(str(value) for value in reminders))

    def save_notes(self):
        raw = self.notes.get('1.0', 'end').strip()
        reminders = [line.strip() for line in self.reminder_text.get('1.0', 'end').splitlines() if line.strip()]
        self.api('/api/days', 'POST', {'study_date': self.selected.isoformat(), 'notes': raw, 'reminders': reminders})
        self.status('Anotações salvas neste computador')

    def selected_day_record(self):
        selected = self.day_tree.selection()
        return self.day_records.get(selected[0]) if selected else None

    def edit_day_selection(self):
        selected = self.selected_day_record()
        if not selected:
            return
        kind, record = selected
        if kind == 'task':
            self.task_dialog(record)
        elif kind == 'event':
            self.event_dialog(record)

    def toggle_day_activity(self):
        selected = self.selected_day_record()
        if not selected or selected[0] != 'activity':
            messagebox.showinfo('Cronômetro', 'Selecione uma atividade para iniciar ou pausar o cronômetro.', parent=self.root)
            return
        activity = selected[1]
        if activity['completed']:
            return
        running = activity.get('started_at')
        if running:
            elapsed = self.elapsed_ms(activity)
            self.api(f"/api/activities/{activity['id']}", 'PATCH', {'elapsed_ms': elapsed, 'started_at': None})
        else:
            for other in self.api('/api/activities/active')['activities']:
                self.api(f"/api/activities/{other['id']}", 'PATCH', {'elapsed_ms': self.elapsed_ms(other), 'started_at': None})
            now = datetime.now().astimezone().isoformat(timespec='seconds')
            self.api(f"/api/activities/{activity['id']}", 'PATCH', {'started_at': now, 'first_started_at': activity.get('first_started_at') or now})
        self.refresh_agenda()

    @staticmethod
    def elapsed_ms(activity):
        value = int(activity.get('elapsed_ms') or 0)
        started = activity.get('started_at')
        if started:
            try:
                beginning = datetime.fromisoformat(started.replace('Z', '+00:00'))
                if beginning.tzinfo is None:
                    beginning = beginning.astimezone()
                value += max(0, int((datetime.now().astimezone() - beginning.astimezone()).total_seconds() * 1000))
            except ValueError:
                pass
        return value

    @staticmethod
    def activity_time(stamp):
        if not stamp:
            return ''
        try:
            parsed = datetime.fromisoformat(stamp.replace(' ', 'T', 1).replace('Z', '+00:00'))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone().strftime('%H:%M')
        except ValueError:
            return ''

    def complete_day_selection(self):
        selected = self.selected_day_record()
        if not selected:
            return
        kind, record = selected
        if kind == 'task':
            self.api(f"/api/tasks/{record['id']}", 'PATCH', {'completed': not record['completed']})
        elif kind == 'activity':
            self.api(f"/api/activities/{record['id']}", 'PATCH', {'elapsed_ms': self.elapsed_ms(record), 'started_at': None, 'completed': True})
        self.refresh_all()

    def delete_day_selection(self):
        selected = self.selected_day_record()
        if not selected:
            return
        kind, record = selected
        if not messagebox.askyesno('Excluir registro', f"Excluir “{record['title']}”?", parent=self.root):
            return
        route = {'task': 'tasks', 'event': 'events', 'activity': 'activities'}[kind]
        self.api(f"/api/{route}/{record['id']}", 'DELETE')
        self.refresh_all()

    def _dialog(self, title, width=520, height=500):
        window = tk.Toplevel(self.root)
        window.title(title)
        window.transient(self.root)
        window.grab_set()
        window.configure(bg=BG)
        window.geometry(f'{width}x{height}')
        window.resizable(True, True)
        return window

    def _form_field(self, parent, label, variable, row, width=38):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky='w', padx=(0, 10), pady=5)
        entry = ttk.Entry(parent, textvariable=variable, width=width)
        entry.grid(row=row, column=1, sticky='ew', pady=5)
        return entry

    def event_dialog(self, existing=None):
        win = self._dialog('Compromisso', 540, 650)
        form = ttk.Frame(win, padding=16)
        form.pack(fill='both', expand=True)
        form.columnconfigure(1, weight=1)
        values = {
            'title': tk.StringVar(value=(existing or {}).get('title', '')),
            'date': tk.StringVar(value=(existing or {}).get('occurrence_date', self.selected.isoformat())),
            'start': tk.StringVar(value=(existing or {}).get('start_time', '09:00')),
            'end': tk.StringVar(value=(existing or {}).get('end_time', '10:00')),
            'category': tk.StringVar(value={'study': 'Estudo', 'class': 'Aula', 'exam': 'Prova', 'revision': 'Revisão', 'appointment': 'Compromisso', 'other': 'Outro'}.get((existing or {}).get('category', 'study'), 'Estudo')),
            'priority': tk.StringVar(value={'low': 'Baixa', 'medium': 'Média', 'high': 'Alta', 'urgent': 'Urgente'}.get((existing or {}).get('priority', 'medium'), 'Média')),
            'color': tk.StringVar(value=(existing or {}).get('color', '#59799b')),
            'frequency': tk.StringVar(value={'daily': 'Diária', 'weekly': 'Semanal', 'monthly': 'Mensal', 'yearly': 'Anual'}.get(((existing or {}).get('recurrence') or {}).get('frequency', ''), 'Não repetir')),
            'interval': tk.StringVar(value=str(((existing or {}).get('recurrence') or {}).get('interval', 1))),
            'until': tk.StringVar(value=((existing or {}).get('recurrence') or {}).get('until') or ''),
            'reminders': tk.StringVar(value=', '.join(str(v) for v in (existing or {}).get('reminders', []))),
        }
        self._form_field(form, 'Título', values['title'], 0)
        self._form_field(form, 'Data (AAAA-MM-DD)', values['date'], 1)
        self._form_field(form, 'Início (HH:MM)', values['start'], 2)
        self._form_field(form, 'Fim (HH:MM)', values['end'], 3)
        ttk.Label(form, text='Descrição').grid(row=4, column=0, sticky='nw', pady=5)
        desc = tk.Text(form, height=4, wrap='word')
        desc.grid(row=4, column=1, sticky='ew', pady=5)
        desc.insert('1.0', (existing or {}).get('description', ''))
        for row, label, key, options in (
            (5, 'Categoria', 'category', ('Estudo', 'Aula', 'Prova', 'Revisão', 'Compromisso', 'Outro')),
            (6, 'Prioridade', 'priority', ('Baixa', 'Média', 'Alta', 'Urgente')),
            (7, 'Repetir', 'frequency', ('Não repetir', 'Diária', 'Semanal', 'Mensal', 'Anual')),
        ):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky='w', pady=5)
            ttk.Combobox(form, textvariable=values[key], values=options, state='readonly').grid(row=row, column=1, sticky='ew', pady=5)
        self._form_field(form, 'A cada (intervalo)', values['interval'], 8)
        self._form_field(form, 'Repetir até (opcional)', values['until'], 9)
        self._form_field(form, 'Lembretes (minutos antes)', values['reminders'], 10)
        ttk.Label(form, text='Cor').grid(row=11, column=0, sticky='w', pady=5)
        color_row = ttk.Frame(form)
        color_row.grid(row=11, column=1, sticky='ew')
        ttk.Entry(color_row, textvariable=values['color']).pack(side='left', fill='x', expand=True)
        ttk.Button(color_row, text='Escolher', command=lambda: self.choose_color(values['color'])).pack(side='left', padx=4)
        def save():
            try:
                recurrence = None
                frequency_key = {'Diária': 'daily', 'Semanal': 'weekly', 'Mensal': 'monthly', 'Anual': 'yearly'}.get(values['frequency'].get())
                if frequency_key:
                    recurrence = {'frequency': frequency_key, 'interval': int(values['interval'].get() or 1), 'until': values['until'].get() or None}
                reminders = [int(part.strip()) for part in values['reminders'].get().split(',') if part.strip()]
                body = {'title': values['title'].get(), 'description': desc.get('1.0', 'end').strip(),
                        'event_date': values['date'].get(), 'start_time': values['start'].get(), 'end_time': values['end'].get(),
                        'category': {'Estudo': 'study', 'Aula': 'class', 'Prova': 'exam', 'Revisão': 'revision', 'Compromisso': 'appointment', 'Outro': 'other'}[values['category'].get()],
                        'priority': {'Baixa': 'low', 'Média': 'medium', 'Alta': 'high', 'Urgente': 'urgent'}[values['priority'].get()], 'color': values['color'].get(),
                        'recurrence': recurrence, 'reminders': reminders}
                if existing:
                    self.api(f"/api/events/{existing['id']}", 'PATCH', body)
                else:
                    try:
                        self.api('/api/events', 'POST', body)
                    except ApiError as error:
                        if 'sobrepõe' in str(error) and messagebox.askyesno('Conflito de horário', f'{error}\n\nSalvar mesmo assim?', parent=win):
                            body['allow_conflict'] = True
                            self.api('/api/events', 'POST', body)
                        else:
                            raise
                win.destroy()
                self.refresh_all()
            except (ApiError, ValueError) as error:
                messagebox.showerror('Compromisso', str(error), parent=win)
        buttons = ttk.Frame(form)
        buttons.grid(row=12, column=0, columnspan=2, sticky='ew', pady=(12, 0))
        if existing:
            ttk.Button(buttons, text='Excluir', command=lambda: self.delete_event(existing, win)).pack(side='left')
        ttk.Button(buttons, text='Cancelar', command=win.destroy).pack(side='right', padx=4)
        ttk.Button(buttons, text='Salvar', style='Accent.TButton', command=save).pack(side='right')

    def choose_color(self, variable):
        selected = colorchooser.askcolor(color=variable.get(), parent=self.root)[1]
        if selected:
            variable.set(selected)

    def delete_event(self, event, win=None):
        if messagebox.askyesno('Excluir compromisso', 'Excluir este compromisso?', parent=win or self.root):
            self.api(f"/api/events/{event['id']}", 'DELETE')
            if win:
                win.destroy()
            self.refresh_all()

    def activity_dialog(self, task=None):
        win = self._dialog('Nova atividade', 440, 310)
        form = ttk.Frame(win, padding=16)
        form.pack(fill='both', expand=True)
        form.columnconfigure(1, weight=1)
        title, category, target = tk.StringVar(), tk.StringVar(value='Estudo'), tk.StringVar()
        self._form_field(form, 'Atividade', title, 0)
        ttk.Label(form, text='Categoria').grid(row=1, column=0, sticky='w', pady=5)
        ttk.Combobox(form, textvariable=category, values=('Estudo', 'Exercício', 'Outro'), state='readonly').grid(row=1, column=1, sticky='ew', pady=5)
        self._form_field(form, 'Meta em minutos (opcional)', target, 2)
        def save():
            try:
                self.api('/api/activities', 'POST', {'study_date': self.selected.isoformat(), 'title': title.get(), 'category': {'Estudo': 'study', 'Exercício': 'exercise', 'Outro': 'other'}[category.get()], 'target_minutes': int(target.get()) if target.get().strip() else None, 'task_id': task['id'] if task else None})
                win.destroy()
                self.refresh_all()
            except (ApiError, ValueError) as error:
                messagebox.showerror('Atividade', str(error), parent=win)
        ttk.Button(form, text='Cancelar', command=win.destroy).grid(row=3, column=0, pady=12)
        ttk.Button(form, text='Criar', style='Accent.TButton', command=save).grid(row=3, column=1, sticky='e', pady=12)

    def load_lists(self):
        self.lists = self.api('/api/lists')['lists']
        names = ['(Todas)'] + [f"{item['name']} · {'Curso' if item['kind'] == 'course' else 'Lista'}" for item in self.lists]
        self.list_filter['values'] = names
        if not self.list_filter.get():
            self.list_filter.set(names[0])

    def list_id_from_filter(self):
        name = self.list_filter.get().split(' · ')[0]
        item = next((value for value in self.lists if value['name'] == name), None)
        return item['id'] if item else None

    def refresh_tasks(self):
        if not hasattr(self, 'task_tree'):
            return
        query = {'view': self.task_view_values.get(self.task_view.get(), 'today')}
        if self.list_id_from_filter():
            query['list_id'] = self.list_id_from_filter()
        priority_values = {'Baixa': 'low', 'Média': 'medium', 'Alta': 'high', 'Urgente': 'urgent'}
        if self.priority_filter.get() in priority_values:
            query['priority'] = priority_values[self.priority_filter.get()]
        if self.search_text.get().strip():
            query['q'] = self.search_text.get().strip()
        data = self.api('/api/tasks?' + urlencode(query))['tasks']
        self._clear_tree(self.task_tree)
        self.task_records.clear()
        for task in data:
            iid = str(task['id'])
            due = ' '.join(part for part in (task.get('due_date') or 'Sem data', task.get('due_time') or '') if part)
            state = 'Concluída' if task['completed'] else ('Atrasada' if task.get('due_date') and task['due_date'] < date.today().isoformat() else 'Aberta')
            self.task_records[iid] = task
            priority_labels = {'low': 'Baixa', 'medium': 'Média', 'high': 'Alta', 'urgent': 'Urgente'}
            self.task_tree.insert('', 'end', iid=iid, values=(due, task['title'], task.get('list_name') or 'Caixa de entrada', priority_labels.get(task['priority'], task['priority']), state))

    def task_dialog(self, existing=None):
        self.load_lists()
        win = self._dialog('Detalhes da tarefa', 580, 700)
        form = ttk.Frame(win, padding=16)
        form.pack(fill='both', expand=True)
        form.columnconfigure(1, weight=1)
        vals = {
            'title': tk.StringVar(value=(existing or {}).get('title', '')),
            'date': tk.StringVar(value=(existing or {}).get('due_date') or (self.selected.isoformat() if not existing else '')),
            'time': tk.StringVar(value=(existing or {}).get('due_time') or ''),
            'priority': tk.StringVar(value={'low': 'Baixa', 'medium': 'Média', 'high': 'Alta', 'urgent': 'Urgente'}.get((existing or {}).get('priority', 'medium'), 'Média')),
            'reminder': tk.StringVar(value=str((existing or {}).get('reminder_minutes') or '')),
            'frequency': tk.StringVar(value={'daily': 'Diária', 'weekdays': 'Dias úteis', 'weekly': 'Semanal', 'monthly': 'Mensal'}.get(((existing or {}).get('recurrence') or {}).get('frequency', ''), 'Não repetir')),
            'interval': tk.StringVar(value=str(((existing or {}).get('recurrence') or {}).get('interval', 1))),
            'weekdays': tk.StringVar(value=','.join(str(x) for x in ((existing or {}).get('recurrence') or {}).get('days', []))),
            'scope': tk.StringVar(value='Esta ocorrência'),
        }
        self._form_field(form, 'Título', vals['title'], 0)
        ttk.Label(form, text='Descrição').grid(row=1, column=0, sticky='nw', pady=5)
        desc = tk.Text(form, height=4, wrap='word')
        desc.grid(row=1, column=1, sticky='ew', pady=5)
        desc.insert('1.0', (existing or {}).get('description', ''))
        ttk.Label(form, text='Curso / lista').grid(row=2, column=0, sticky='w', pady=5)
        list_names = ['(Caixa de entrada)'] + [f"{item['id']} · {item['name']}" for item in self.lists]
        selected_list = tk.StringVar(value=next((f"{item['id']} · {item['name']}" for item in self.lists if item['id'] == (existing or {}).get('list_id')), list_names[0]))
        ttk.Combobox(form, textvariable=selected_list, values=list_names, state='readonly').grid(row=2, column=1, sticky='ew', pady=5)
        self._form_field(form, 'Data (AAAA-MM-DD)', vals['date'], 3)
        self._form_field(form, 'Horário (HH:MM)', vals['time'], 4)
        ttk.Label(form, text='Prioridade').grid(row=5, column=0, sticky='w', pady=5)
        ttk.Combobox(form, textvariable=vals['priority'], values=('Baixa', 'Média', 'Alta', 'Urgente'), state='readonly').grid(row=5, column=1, sticky='ew', pady=5)
        ttk.Label(form, text='Checklist (um item por linha)').grid(row=6, column=0, sticky='nw', pady=5)
        checklist = tk.Text(form, height=4, wrap='word')
        checklist.grid(row=6, column=1, sticky='ew', pady=5)
        checklist.insert('1.0', '\n'.join(item.get('text', '') for item in (existing or {}).get('checklist', [])))
        ttk.Label(form, text='Repetir').grid(row=7, column=0, sticky='w', pady=5)
        ttk.Combobox(form, textvariable=vals['frequency'], values=('Não repetir', 'Diária', 'Dias úteis', 'Semanal', 'Mensal'), state='readonly').grid(row=7, column=1, sticky='ew', pady=5)
        self._form_field(form, 'A cada (intervalo)', vals['interval'], 8)
        self._form_field(form, 'Dias semanais (0=seg, 6=dom)', vals['weekdays'], 9)
        self._form_field(form, 'Lembrete (minutos antes)', vals['reminder'], 10)
        if existing and existing.get('series_id'):
            ttk.Label(form, text='Aplicar na série').grid(row=11, column=0, sticky='w', pady=5)
            ttk.Combobox(form, textvariable=vals['scope'], values=('Esta ocorrência', 'Esta e futuras'), state='readonly').grid(row=11, column=1, sticky='ew', pady=5)
        def save():
            try:
                list_text = selected_list.get()
                list_id = int(list_text.split(' · ', 1)[0]) if list_text.startswith(tuple(str(item['id']) for item in self.lists)) else None
                recurrence = None
                recurrence_key = {'Diária': 'daily', 'Dias úteis': 'weekdays', 'Semanal': 'weekly', 'Mensal': 'monthly'}.get(vals['frequency'].get())
                if recurrence_key:
                    recurrence = {'frequency': recurrence_key, 'interval': int(vals['interval'].get() or 1)}
                    if recurrence['frequency'] == 'weekly':
                        recurrence['days'] = [int(day.strip()) for day in vals['weekdays'].get().split(',') if day.strip()]
                body = {'title': vals['title'].get(), 'description': desc.get('1.0', 'end').strip(), 'list_id': list_id,
                        'due_date': vals['date'].get() or None, 'due_time': vals['time'].get() or None,
                        'priority': {'Baixa': 'low', 'Média': 'medium', 'Alta': 'high', 'Urgente': 'urgent'}[vals['priority'].get()], 'checklist': [line.strip() for line in checklist.get('1.0', 'end').splitlines() if line.strip()],
                        'recurrence': recurrence, 'reminder_minutes': int(vals['reminder'].get()) if vals['reminder'].get().strip() else None}
                if existing:
                    body['scope'] = 'future' if vals['scope'].get() == 'Esta e futuras' else 'one'
                    self.api(f"/api/tasks/{existing['id']}", 'PATCH', body)
                else:
                    self.api('/api/tasks', 'POST', body)
                win.destroy()
                self.refresh_all()
            except (ApiError, ValueError) as error:
                messagebox.showerror('Tarefa', str(error), parent=win)
        buttons = ttk.Frame(form)
        buttons.grid(row=12, column=0, columnspan=2, sticky='ew', pady=(10, 0))
        if existing:
            ttk.Button(buttons, text='Excluir', command=lambda: self.delete_task(existing, win)).pack(side='left')
        ttk.Button(buttons, text='Cancelar', command=win.destroy).pack(side='right', padx=4)
        ttk.Button(buttons, text='Salvar', style='Accent.TButton', command=save).pack(side='right')

    def _selected_task(self):
        selected = self.task_tree.selection()
        return self.task_records.get(selected[0]) if selected else None

    def edit_task_selection(self):
        task = self._selected_task()
        if task:
            self.task_dialog(task)

    def toggle_task_selection(self):
        task = self._selected_task()
        if task:
            self.api(f"/api/tasks/{task['id']}", 'PATCH', {'completed': not task['completed']})
            self.refresh_all()

    def focus_task_selection(self):
        task = self._selected_task()
        if not task:
            return
        self.selected = date.fromisoformat(task['due_date']) if task.get('due_date') else date.today()
        self.month = self.selected.replace(day=1)
        self.api('/api/activities', 'POST', {'study_date': self.selected.isoformat(), 'title': task['title'][:70], 'category': 'study', 'task_id': task['id']})
        self.tabs.select(self.agenda)
        self.refresh_agenda()
        self.toggle_day_activity_by_latest()

    def toggle_day_activity_by_latest(self):
        state = self.api('/api/state?' + urlencode({'date': self.selected.isoformat(), 'start': self.selected.isoformat(), 'end': self.selected.isoformat()}))
        activity = state['activities'][-1]
        for other in self.api('/api/activities/active')['activities']:
            self.api(f"/api/activities/{other['id']}", 'PATCH', {'elapsed_ms': self.elapsed_ms(other), 'started_at': None})
        now = datetime.now().astimezone().isoformat(timespec='seconds')
        self.api(f"/api/activities/{activity['id']}", 'PATCH', {'started_at': now, 'first_started_at': now})
        self.refresh_agenda()

    def delete_task(self, task, win=None):
        if messagebox.askyesno('Excluir tarefa', f"Excluir “{task['title']}”?", parent=win or self.root):
            self.api(f"/api/tasks/{task['id']}", 'DELETE')
            if win:
                win.destroy()
            self.refresh_all()

    def delete_task_selection(self):
        task = self._selected_task()
        if task:
            self.delete_task(task)

    def refresh_habits(self):
        data = self.api('/api/habits?' + urlencode({'date': self.habit_date.get()}))['habits']
        self._clear_tree(self.habit_tree)
        self.habit_records.clear()
        days = ('Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom')
        for habit in data:
            iid = str(habit['id'])
            self.habit_records[iid] = habit
            day_text = ', '.join(days[index] for index in habit['weekdays'])
            self.habit_tree.insert('', 'end', iid=iid, values=('✓' if habit['completed'] else '□', habit['name'], habit.get('list_name') or '', day_text))

    def habit_dialog(self, existing=None):
        self.load_lists()
        win = self._dialog('Editar hábito' if existing else 'Novo hábito', 480, 370)
        form = ttk.Frame(win, padding=16)
        form.pack(fill='both', expand=True)
        form.columnconfigure(1, weight=1)
        name = tk.StringVar(value=(existing or {}).get('name', ''))
        self._form_field(form, 'Nome do hábito', name, 0)
        ttk.Label(form, text='Curso / lista').grid(row=1, column=0, sticky='w', pady=5)
        list_values = ['(Sem vínculo)'] + [f"{item['id']} · {item['name']}" for item in self.lists]
        selected_list = tk.StringVar(value=next((f"{item['id']} · {item['name']}" for item in self.lists if item['id'] == (existing or {}).get('list_id')), list_values[0]))
        ttk.Combobox(form, textvariable=selected_list, values=list_values, state='readonly').grid(row=1, column=1, sticky='ew', pady=5)
        ttk.Label(form, text='Dias programados').grid(row=2, column=0, sticky='nw', pady=5)
        labels = ('Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom')
        selected_days = (existing or {}).get('weekdays') or [0, 1, 2, 3, 4]
        day_vars = [tk.BooleanVar(value=index in selected_days) for index in range(7)]
        days = ttk.Frame(form)
        days.grid(row=2, column=1, sticky='w')
        for index, label in enumerate(labels):
            ttk.Checkbutton(days, text=label, variable=day_vars[index]).grid(row=index // 4, column=index % 4, sticky='w', padx=(0, 8))
        def save():
            chosen = [index for index, variable in enumerate(day_vars) if variable.get()]
            try:
                prefix = selected_list.get().split(' · ', 1)[0]
                body = {'name': name.get(), 'list_id': int(prefix) if prefix.isdigit() else None, 'weekdays': chosen}
                if existing:
                    self.api(f"/api/habits/{existing['id']}", 'PATCH', body)
                else:
                    self.api('/api/habits', 'POST', body)
                win.destroy()
                self.refresh_habits()
            except (ApiError, ValueError) as error:
                messagebox.showerror('Hábito', str(error), parent=win)
        buttons = ttk.Frame(form)
        buttons.grid(row=3, column=0, columnspan=2, sticky='e', pady=(15, 0))
        ttk.Button(buttons, text='Cancelar', command=win.destroy).pack(side='right', padx=4)
        ttk.Button(buttons, text='Salvar', style='Accent.TButton', command=save).pack(side='right')

    def _selected_habit(self):
        selected = self.habit_tree.selection()
        return self.habit_records.get(selected[0]) if selected else None

    def toggle_habit_selection(self):
        habit = self._selected_habit()
        if habit:
            self.api(f"/api/habits/{habit['id']}/log", 'POST', {'habit_date': self.habit_date.get(), 'completed': not habit['completed']})
            self.refresh_habits()

    def edit_habit_selection(self):
        habit = self._selected_habit()
        if habit:
            self.habit_dialog(habit)

    def delete_habit_selection(self):
        habit = self._selected_habit()
        if habit and messagebox.askyesno('Excluir hábito', f"Excluir “{habit['name']}” e seus registros?", parent=self.root):
            self.api(f"/api/habits/{habit['id']}", 'DELETE')
            self.refresh_habits()

    def manage_lists(self):
        self.load_lists()
        win = self._dialog('Cursos e listas', 460, 430)
        row = ttk.Frame(win, padding=12)
        row.pack(fill='both', expand=True)
        box = tk.Listbox(row, height=12)
        box.pack(fill='both', expand=True)
        for item in self.lists:
            box.insert('end', f"{item['id']}  ·  {item['name']} ({'curso' if item['kind'] == 'course' else 'lista'})")
        def add(kind):
            name = simpledialog.askstring('Novo curso/lista', 'Nome:', parent=win)
            if name:
                try:
                    self.api('/api/lists', 'POST', {'name': name, 'kind': kind})
                    self.load_lists()
                    box.delete(0, 'end')
                    for item in self.lists:
                        box.insert('end', f"{item['id']}  ·  {item['name']} ({'curso' if item['kind'] == 'course' else 'lista'})")
                    self.refresh_tasks()
                except ApiError as error:
                    messagebox.showerror('Cursos e listas', str(error), parent=win)
        def delete():
            if box.curselection():
                item = self.lists[box.curselection()[0]]
                if messagebox.askyesno('Excluir curso/lista', 'As tarefas serão mantidas na Caixa de entrada. Continuar?', parent=win):
                    self.api(f"/api/lists/{item['id']}", 'DELETE')
                    self.load_lists()
                    box.delete(0, 'end')
                    for value in self.lists:
                        box.insert('end', f"{value['id']}  ·  {value['name']} ({'curso' if value['kind'] == 'course' else 'lista'})")
        controls = ttk.Frame(row)
        controls.pack(fill='x', pady=(8, 0))
        ttk.Button(controls, text='+ Curso', command=lambda: add('course')).pack(side='left')
        ttk.Button(controls, text='+ Lista', command=lambda: add('list')).pack(side='left', padx=5)
        ttk.Button(controls, text='Excluir', command=delete).pack(side='right')

    def refresh_summary(self):
        if not hasattr(self, 'summary_date'):
            return
        start = date.fromisoformat(self.summary_date.get())
        end = start + timedelta(days=6)
        result = self.api('/api/summary?' + urlencode({'start': start.isoformat(), 'end': end.isoformat()}))
        self._clear_tree(self.sum_tasks)
        self._clear_tree(self.sum_focus)
        for item in result['completed']:
            self.sum_tasks.insert('', 'end', values=(item['name'], item['count']))
        for item in result['focus']:
            self.sum_focus.insert('', 'end', values=(item['name'], item['minutes']))
        self.summary_total.configure(text=f"{result['total_completed']} tarefas concluídas  ·  {result['total_focus_minutes']} min de foco")

    def desktop_note_dialog(self, existing=None):
        win = self._dialog('Bilhete importante', 500, 470)
        win.configure(bg='#fff6d8')
        form = ttk.Frame(win, padding=16)
        form.pack(fill='both', expand=True)
        form.columnconfigure(1, weight=1)
        title = tk.StringVar(value=(existing or {}).get('title', ''))
        self._form_field(form, 'O que não posso esquecer?', title, 0)
        ttk.Label(form, text='Detalhes').grid(row=1, column=0, sticky='nw', pady=5)
        message = tk.Text(form, height=6, wrap='word')
        message.grid(row=1, column=1, sticky='ew', pady=5)
        message.insert('1.0', (existing or {}).get('message', ''))
        due_date = tk.StringVar(value=date.today().strftime('%d/%m/%Y'))
        due_time = tk.StringVar(value='')
        if existing and existing.get('remind_at'):
            try:
                dt = datetime.fromisoformat(existing['remind_at'].replace('Z', '+00:00')).astimezone()
                due_date.set(dt.strftime('%d/%m/%Y'))
                due_time.set(dt.strftime('%H:%M'))
            except ValueError:
                pass
        ttk.Label(form, text='Lembrete no desktop (opcional)').grid(row=2, column=0, sticky='w', pady=5)
        when = ttk.Frame(form)
        when.grid(row=2, column=1, sticky='ew', pady=5)
        ttk.Label(when, text='Data (dd/mm/aaaa)').pack(side='left')
        ttk.Entry(when, textvariable=due_date, width=13).pack(side='left', padx=(4, 10))
        ttk.Label(when, text='Hora (HH:MM)').pack(side='left')
        ttk.Entry(when, textvariable=due_time, width=7).pack(side='left', padx=(4, 0))
        ttk.Label(form, text='O bilhete aparece agora. Para receber outro aviso, informe a hora; a data começa em hoje.', wraplength=390).grid(row=3, column=1, sticky='w', pady=5)
        def save():
            try:
                remind_at = parse_desktop_reminder(due_date.get(), due_time.get())
                body = {'title': title.get(), 'message': message.get('1.0', 'end').strip(), 'remind_at': remind_at}
                if existing:
                    body['alerted_at'] = None
                    note = self.api(f"/api/desktop-notes/{existing['id']}", 'PATCH', body)['note']
                else:
                    note = self.api('/api/desktop-notes', 'POST', body)['note']
                win.destroy()
                self.show_desktop_note(note)
                self.refresh_desktop_note_manager()
            except (ApiError, ValueError) as error:
                messagebox.showerror('Bilhete importante', str(error), parent=win)
        buttons = ttk.Frame(form)
        buttons.grid(row=4, column=0, columnspan=2, sticky='e', pady=(14, 0))
        ttk.Button(buttons, text='Cancelar', command=win.destroy).pack(side='right', padx=4)
        ttk.Button(buttons, text='Salvar bilhete', style='Accent.TButton', command=save).pack(side='right')

    def show_desktop_note(self, note, alert=False):
        note_id = int(note['id'])
        if alert:
            self.root.deiconify()
            self.root.lift()
            self.root.bell()
        existing = self.note_windows.get(note_id)
        if existing and existing['window'].winfo_exists():
            existing['title'].configure(text=note['title'])
            existing['message'].configure(text=note.get('message') or 'Este é um bilhete importante.')
            existing['window'].deiconify()
            existing['window'].lift()
            existing['window'].attributes('-topmost', True)
            existing['window'].state('normal')
            return
        window = tk.Toplevel(self.root)
        window.title('Lembrete importante — Meu Ritmo')
        window.geometry('390x290')
        window.minsize(330, 220)
        window.configure(bg='#fff1b8')
        window.attributes('-topmost', True)
        screen_x = max(0, window.winfo_screenwidth() - 420)
        window.geometry(f'390x290+{screen_x}+70')
        window.columnconfigure(0, weight=1)
        tk.Label(window, text='⚠  NÃO ESQUECER', bg='#fff1b8', fg='#835d00', font=('Segoe UI Semibold', 10)).pack(anchor='w', padx=18, pady=(17, 5))
        title_label = tk.Label(window, text=note['title'], bg='#fff1b8', fg='#3c310d', font=('Segoe UI Semibold', 18), wraplength=350, justify='left')
        title_label.pack(fill='x', padx=18, pady=(0, 7))
        message_label = tk.Label(window, text=note.get('message') or 'Este é um bilhete importante.', bg='#fff1b8', fg='#493e20', font=('Segoe UI', 11), wraplength=350, justify='left', anchor='nw')
        message_label.pack(fill='both', expand=True, padx=18, pady=4)
        if note.get('remind_at'):
            try:
                due = datetime.fromisoformat(note['remind_at'].replace('Z', '+00:00')).astimezone()
                when_label = tk.Label(window, text=f"Lembrete: {due.strftime('%d/%m às %H:%M')}", bg='#fff1b8', fg='#835d00')
                when_label.pack(anchor='w', padx=18, pady=(2, 5))
            except ValueError:
                pass
        controls = tk.Frame(window, bg='#fff1b8')
        controls.pack(fill='x', padx=14, pady=(4, 15))
        tk.Button(controls, text='✓ Feito', command=lambda n=note: self.complete_desktop_note(n), bg=GREEN, fg='white', relief='flat', padx=12, pady=7).pack(side='left', padx=4)
        tk.Button(controls, text='Lembrar em 5 min', command=lambda n=note, w=window: self.snooze_desktop_note(n, w), relief='flat', padx=9, pady=7).pack(side='left', padx=4)
        tk.Button(controls, text='Fechar', command=window.withdraw, relief='flat', padx=8, pady=7).pack(side='right', padx=4)
        window.protocol('WM_DELETE_WINDOW', window.withdraw)
        self.note_windows[note_id] = {'window': window, 'title': title_label, 'message': message_label}

    def complete_desktop_note(self, note):
        self.api(f"/api/desktop-notes/{note['id']}", 'PATCH', {'completed': True})
        window = self.note_windows.pop(int(note['id']), {}).get('window')
        if window and window.winfo_exists():
            window.destroy()
        self.refresh_desktop_note_manager()

    def snooze_desktop_note(self, note, window):
        remind_at = (datetime.now().astimezone() + timedelta(minutes=5)).isoformat(timespec='seconds')
        self.api(f"/api/desktop-notes/{note['id']}", 'PATCH', {'remind_at': remind_at, 'alerted_at': None})
        window.withdraw()
        self.refresh_desktop_note_manager()

    def show_pending_notes(self):
        try:
            now = datetime.now().astimezone()
            notes = self.api('/api/desktop-notes')['notes']
            for note in notes:
                if not note.get('remind_at'):
                    self.show_desktop_note(note)
                else:
                    try:
                        due = datetime.fromisoformat(note['remind_at'].replace('Z', '+00:00')).astimezone()
                        if due <= now:
                            self.show_desktop_note(note, alert=True)
                    except ValueError:
                        continue
        except ApiError:
            pass

    def manage_desktop_notes(self):
        win = self._dialog('Meus bilhetes importantes', 590, 440)
        frame = ttk.Frame(win, padding=12)
        frame.pack(fill='both', expand=True)
        tree = ttk.Treeview(frame, columns=('title', 'reminder'), show='headings')
        tree.heading('title', text='Bilhete')
        tree.heading('reminder', text='Lembrar em')
        tree.column('title', width=350, anchor='w')
        tree.column('reminder', width=170, anchor='w')
        tree.pack(fill='both', expand=True)
        records = {}
        def reload_rows():
            records.clear()
            self._clear_tree(tree)
            for note in self.api('/api/desktop-notes')['notes']:
                iid = str(note['id'])
                records[iid] = note
                reminder = ''
                if note.get('remind_at'):
                    try:
                        reminder = datetime.fromisoformat(note['remind_at'].replace('Z', '+00:00')).astimezone().strftime('%d/%m/%Y %H:%M')
                    except ValueError:
                        reminder = note['remind_at']
                tree.insert('', 'end', iid=iid, values=(note['title'], reminder or 'Sem horário'))
        def chosen():
            selection = tree.selection()
            return records.get(selection[0]) if selection else None
        def show():
            note = chosen()
            if note:
                self.show_desktop_note(note)
        def edit():
            note = chosen()
            if note:
                win.destroy()
                self.desktop_note_dialog(note)
        def done():
            note = chosen()
            if note:
                self.complete_desktop_note(note)
                reload_rows()
        def delete():
            note = chosen()
            if note and messagebox.askyesno('Excluir bilhete', f"Excluir “{note['title']}”?", parent=win):
                self.api(f"/api/desktop-notes/{note['id']}", 'DELETE')
                current = self.note_windows.pop(int(note['id']), {}).get('window')
                if current and current.winfo_exists():
                    current.destroy()
                reload_rows()
        tree.bind('<Double-1>', lambda _e: show())
        buttons = ttk.Frame(frame)
        buttons.pack(fill='x', pady=(8, 0))
        ttk.Button(buttons, text='Mostrar no desktop', command=show).pack(side='left')
        ttk.Button(buttons, text='Editar', command=edit).pack(side='left', padx=4)
        ttk.Button(buttons, text='Feito', command=done).pack(side='left')
        ttk.Button(buttons, text='Excluir', command=delete).pack(side='right')
        reload_rows()
        self.note_manager_refresh = reload_rows

    def refresh_desktop_note_manager(self):
        if self.note_manager_refresh:
            try:
                self.note_manager_refresh()
            except tk.TclError:
                self.note_manager_refresh = None

    def poll_reminders(self):
        try:
            due = self.api('/api/reminders/due')['tasks']
            if due:
                lines = '\n'.join(f"• {item['title']} — {item.get('due_time') or ''}" for item in due)
                messagebox.showinfo('Lembrete de tarefa', lines, parent=self.root)
            for note in self.api('/api/desktop-notes/due')['notes']:
                self.show_desktop_note(note, alert=True)
        except ApiError:
            pass
        self.root.after(5000, self.poll_reminders)

    def update_clock(self):
        running = []
        try:
            running = self.api('/api/activities/active')['activities']
        except ApiError:
            pass
        if running:
            activity = running[0]
            elapsed = self.elapsed_ms(activity) // 1000
            h, rem = divmod(elapsed, 3600)
            m, s = divmod(rem, 60)
            self.clock_label.configure(text=f"Cronômetro  {activity['title']}  {h:02}:{m:02}:{s:02}")
        else:
            self.clock_label.configure(text='Dados locais • sem internet')
        self.root.after(1000, self.update_clock)

    def _tab_change_safe(self):
        self.safe(self.refresh_agenda)

    def status(self, message):
        self.clock_label.configure(text=message)

    def close(self):
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def launch(handler_class):
    NativePlanner(handler_class).run()
