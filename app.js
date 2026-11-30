window.__meuRitmoScriptStarted=true;

const monthNames=['janeiro','fevereiro','março','abril','maio','junho','julho','agosto','setembro','outubro','novembro','dezembro'];
const weekdays=['SEG','TER','QUA','QUI','SEX','SÁB','DOM'];
const today=new Date();today.setHours(0,0,0,0);
let selectedDate=new Date(today),viewMonth=new Date(today.getFullYear(),today.getMonth(),1),viewType='month';
let monthActivities=[],agendaEvents=[],monthTasks=[],currentDay={notes:'',reminders:[]},toastTimer,notesSaveTimer,notesDraft=null,notesSaving=false;
const $=selector=>document.querySelector(selector);
const keyOf=date=>`${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`;
const atNoon=date=>new Date(date.getFullYear(),date.getMonth(),date.getDate(),12);
const escapeHtml=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const prettyDate=date=>new Intl.DateTimeFormat('pt-BR',{weekday:'long',day:'numeric',month:'long'}).format(date);
const formatMs=ms=>{let sec=Math.max(0,Math.floor(ms/1000));const h=Math.floor(sec/3600),m=Math.floor(sec%3600/60),s=sec%60;return[h,m,s].map(n=>String(n).padStart(2,'0')).join(':')};
const formatMinutes=ms=>{const m=Math.floor(ms/60000);return m<60?`${m} min`:`${Math.floor(m/60)} h ${String(m%60).padStart(2,'0')} min`};
function activityTime(activity){const raw=activity.first_started_at||activity.started_at||activity.created_at;if(!raw)return'--:--';const value=raw.includes('T')?raw:`${raw.replace(' ','T')}Z`;const date=new Date(value);return Number.isNaN(date.getTime())?'--:--':new Intl.DateTimeFormat('pt-BR',{hour:'2-digit',minute:'2-digit'}).format(date)}
const elapsed=activity=>(activity.elapsed_ms||0)+(activity.started_at?Math.max(0,Date.now()-new Date(activity.started_at).getTime()):0);
const addDays=(date,amount)=>{const result=atNoon(date);result.setDate(result.getDate()+amount);return result};
function toast(message){const element=$('#toast');element.textContent=message;element.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>element.hidden=true,3000)}
function status(message,error=false){$('#syncStatus').textContent=`● ${message}`;$('#syncStatus').classList.toggle('error-status',error)}
async function api(path,options={}){const response=await fetch(`/api/${path}`,{headers:{'Content-Type':'application/json'},...options});const body=await response.json().catch(()=>({}));if(!response.ok){const error=new Error(body.error||`Erro local ${response.status}`);error.conflicts=body.conflicts||[];throw error}return body}
function viewRange(){
  if(viewType==='day')return{start:keyOf(selectedDate),end:keyOf(selectedDate)};
  if(viewType==='week'){const monday=atNoon(selectedDate);monday.setDate(monday.getDate()-((monday.getDay()+6)%7));return{start:keyOf(monday),end:keyOf(addDays(monday,6))}}
  if(viewType==='year')return{start:`${viewMonth.getFullYear()}-01-01`,end:`${viewMonth.getFullYear()}-12-31`};
  const first=new Date(viewMonth.getFullYear(),viewMonth.getMonth(),1,12),offset=(first.getDay()+6)%7,last=new Date(viewMonth.getFullYear(),viewMonth.getMonth()+1,0,12).getDate(),cells=Math.ceil((offset+last)/7)*7;
  return{start:keyOf(addDays(first,-offset)),end:keyOf(addDays(first,-offset+cells-1))};
}
async function refresh(){
  status('Atualizando agenda…');
  const range=viewRange(),date=keyOf(selectedDate);
  const [state,agenda,tasks]=await Promise.all([api(`state?start=${range.start}&end=${range.end}&date=${date}`),api(`events?start=${range.start}&end=${range.end}`),api(`tasks?view=range&start=${range.start}&end=${range.end}`)]);
  monthActivities=state.activities||[];agendaEvents=agenda.events||[];monthTasks=tasks.tasks||[];currentDay=state.day||{notes:'',reminders:[]};
  status('Salvo neste computador');render();
}
function dayActivities(){return monthActivities.filter(activity=>activity.study_date===keyOf(selectedDate))}
function dayTotal(){return dayActivities().reduce((sum,activity)=>sum+elapsed(activity),0)}
function recurrenceLabel(rule){if(!rule)return'';const labels={daily:'diária',weekly:'semanal',monthly:'mensal',yearly:'anual'};return` · Repete ${labels[rule.frequency]||''}`}
function filteredEvents(){
  const category=$('#filterCategory').value,priority=$('#filterPriority').value,query=$('#filterSearch').value.trim().toLocaleLowerCase('pt-BR');
  return agendaEvents.filter(event=>(!category||event.category===category)&&(!priority||event.priority===priority)&&(!query||`${event.title} ${event.description}`.toLocaleLowerCase('pt-BR').includes(query)));
}
function conflictingEventKeys(events){
  const keys=new Set();
  for(let i=0;i<events.length;i++)for(let j=i+1;j<events.length;j++){
    const a=events[i],b=events[j];
    if(a.occurrence_date===b.occurrence_date&&a.id!==b.id&&a.start_time<b.end_time&&a.end_time>b.start_time){keys.add(`${a.id}:${a.occurrence_date}`);keys.add(`${b.id}:${b.occurrence_date}`)}
  }
  return keys;
}
function eventMarkup(event,conflicts){
  const conflict=conflicts.has(`${event.id}:${event.occurrence_date}`),color=escapeHtml(event.color);
  return`<button class="event-chip ${conflict?'conflict':''}" style="--event-color:${color}" draggable="true" data-event-id="${event.id}" data-occurrence="${event.occurrence_date}" title="${escapeHtml(event.title)}${conflict?' · Conflito de horário':''}"><span class="event-time">${event.start_time}</span> ${escapeHtml(event.title)}</button>`;
}
function activitiesOn(date){return monthActivities.filter(activity=>activity.study_date===keyOf(date))}
function tasksOn(date){return monthTasks.filter(task=>task.due_date===keyOf(date))}
function selectStudyDate(date){selectedDate=atNoon(date);viewMonth=new Date(date.getFullYear(),date.getMonth(),1);viewType='day';$('#calendarView').value='day';refresh().then(()=>document.querySelector('#calendarGrid').scrollIntoView({behavior:'smooth',block:'start'})).catch(error=>toast(`Não foi possível abrir este dia: ${error.message}`))}
function renderMonth(){
  const grid=$('#calendarGrid'),year=viewMonth.getFullYear(),month=viewMonth.getMonth(),first=new Date(year,month,1,12),offset=(first.getDay()+6)%7,last=new Date(year,month+1,0,12).getDate(),count=Math.ceil((offset+last)/7)*7,events=filteredEvents(),conflicts=conflictingEventKeys(agendaEvents);
  grid.className='calendar-grid view-month';grid.innerHTML=weekdays.map(day=>`<div class="weekday">${day}</div>`).join('');
  for(let index=0;index<count;index++){
    const date=addDays(first,index-offset),key=keyOf(date),items=events.filter(event=>event.occurrence_date===key),activities=activitiesOn(date),tasks=tasksOn(date),cell=document.createElement('div');
    cell.className='day-cell';cell.setAttribute('role','button');cell.tabIndex=0;cell.dataset.date=key;
    if(date.getMonth()!==month)cell.classList.add('outside');if(key===keyOf(selectedDate))cell.classList.add('selected');if(key===keyOf(today))cell.classList.add('today');
    cell.innerHTML=`<span class="day-number">${date.getDate()}</span>${activities.map(activity=>`<div class="activity-chip" title="Atividade registrada">${activityTime(activity)} · ${escapeHtml(activity.title)} · ${formatMinutes(elapsed(activity))}</div>`).join('')}${tasks.slice(0,3).map(task=>`<button type="button" class="calendar-task-chip ${task.completed?'is-complete':''}" data-calendar-task-id="${task.id}" title="Abrir tarefa">${task.due_time?`${task.due_time} · `:''}${escapeHtml(task.title)}</button>`).join('')}${tasks.length>3?`<small class="more-events">+${tasks.length-3} tarefas</small>`:''}${items.slice(0,3).map(event=>eventMarkup(event,conflicts)).join('')}${items.length>3?`<small class="more-events">+${items.length-3} compromissos</small>`:''}`;
    cell.addEventListener('click',event=>{if(event.target.closest('[data-event-id],[data-calendar-task-id]'))return;selectStudyDate(date)});
    cell.addEventListener('keydown',event=>{if((event.key==='Enter'||event.key===' ')&&event.target===cell){event.preventDefault();selectStudyDate(date)}});
    makeDropTarget(cell,async payload=>moveEvent(payload,key));grid.append(cell);
  }
}
function weekDates(){if(viewType==='day')return[atNoon(selectedDate)];const monday=atNoon(selectedDate);monday.setDate(monday.getDate()-((monday.getDay()+6)%7));return Array.from({length:7},(_,index)=>addDays(monday,index))}
function renderTimeline(){
  const grid=$('#calendarGrid'),dates=weekDates(),events=filteredEvents(),conflicts=conflictingEventKeys(agendaEvents);grid.className='calendar-grid view-timeline';
  let html=`<div class="timeline-grid" style="--day-count:${dates.length}"><div class="timeline-corner"></div>${dates.map(date=>`<button class="timeline-head timeline-day-head ${keyOf(date)===keyOf(selectedDate)?'selected':''}" data-select-date="${keyOf(date)}">${weekdays[(date.getDay()+6)%7]} ${date.getDate()}</button>`).join('')}`;
  html+='<div class="time-label activities-time-label">Dia</div>';
  for(const date of dates){const activities=activitiesOn(date),tasks=tasksOn(date);html+=`<div class="day-activities-slot">${activities.map(activity=>`<div class="activity-chip day-activity-chip">${activityTime(activity)} · ${escapeHtml(activity.title)} · ${formatMinutes(elapsed(activity))}</div>`).join('')}${tasks.map(task=>`<button type="button" class="calendar-task-chip day-task-chip ${task.completed?'is-complete':''}" data-calendar-task-id="${task.id}">${task.due_time?`${task.due_time} · `:''}${escapeHtml(task.title)}</button>`).join('')}${!activities.length&&!tasks.length?'<span class="day-empty-label">Sem atividades ou tarefas</span>':''}</div>`}
  for(let hour=6;hour<=23;hour++){
    html+=`<div class="time-label">${String(hour).padStart(2,'0')}:00</div>`;
    for(const date of dates){const key=keyOf(date),slotEvents=events.filter(event=>event.occurrence_date===key&&Number(event.start_time.slice(0,2))===hour);html+=`<div class="time-slot" data-date="${key}" data-hour="${hour}" title="Duplo clique para criar compromisso">${slotEvents.map(event=>`${eventMarkup(event,conflicts).replace('</button>',`<small>${event.start_time}–${event.end_time}${recurrenceLabel(event.recurrence)}</small></button>`)}`).join('')}</div>`}
  }
  grid.innerHTML=html+'</div>';
  grid.querySelectorAll('[data-select-date]').forEach(button=>button.addEventListener('click',()=>{const [y,m,d]=button.dataset.selectDate.split('-').map(Number);selectedDate=new Date(y,m-1,d,12);renderDay();renderTimeline()}));
  grid.querySelectorAll('.time-slot').forEach(slot=>{makeDropTarget(slot,payload=>moveEvent(payload,slot.dataset.date,Number(slot.dataset.hour)));slot.addEventListener('dblclick',()=>openEventDialog(null,slot.dataset.date,`${String(slot.dataset.hour).padStart(2,'0')}:00`))});
}
function renderYear(){
  const grid=$('#calendarGrid'),year=viewMonth.getFullYear(),events=filteredEvents();grid.className='calendar-grid view-year';let html='<div class="year-grid">';
  for(let month=0;month<12;month++){
    const first=new Date(year,month,1,12),offset=(first.getDay()+6)%7,last=new Date(year,month+1,0,12).getDate();
    html+=`<section class="year-month"><button class="year-month-title" data-open-month="${month}">${monthNames[month][0].toUpperCase()+monthNames[month].slice(1)}</button><div class="mini-days">${weekdays.map(day=>`<span class="mini-weekday">${day[0]}</span>`).join('')}`;
    for(let n=0;n<42;n++){const day=n-offset+1;if(day<1||day>last){html+='<span class="mini-day outside"></span>';continue}const date=new Date(year,month,day,12),key=keyOf(date),hasEvents=events.some(event=>event.occurrence_date===key)||activitiesOn(date).length;html+=`<button class="mini-day ${hasEvents?'has-events':''} ${key===keyOf(selectedDate)?'selected':''}" data-year-date="${key}">${day}</button>`}
    html+='</div></section>';
  }
  grid.innerHTML=html+'</div>';
  grid.querySelectorAll('[data-open-month]').forEach(button=>button.addEventListener('click',()=>{viewMonth=new Date(year,Number(button.dataset.openMonth),1);selectedDate=new Date(year,Number(button.dataset.openMonth),1,12);viewType='month';$('#calendarView').value=viewType;refresh().catch(error=>toast(error.message))}));
  grid.querySelectorAll('[data-year-date]').forEach(button=>button.addEventListener('click',()=>{const[y,m,d]=button.dataset.yearDate.split('-').map(Number);selectedDate=new Date(y,m-1,d,12);viewMonth=new Date(y,m-1,1);viewType='month';$('#calendarView').value=viewType;refresh().catch(error=>toast(error.message))}));
}
function updateCalendarHeading(){
  let label;
  if(viewType==='year')label=String(viewMonth.getFullYear());
  else if(viewType==='day')label=prettyDate(selectedDate);
  else if(viewType==='week'){const dates=weekDates();label=`${dates[0].getDate()}–${dates[6].getDate()} ${monthNames[dates[6].getMonth()]} ${dates[6].getFullYear()}`}
  else label=`${monthNames[viewMonth.getMonth()][0].toUpperCase()+monthNames[viewMonth.getMonth()].slice(1)} ${viewMonth.getFullYear()}`;
  $('#monthLabel').textContent=label;$('#calendarTitle').textContent=label;
}
function renderCalendar(){updateCalendarHeading();if(viewType==='day'||viewType==='week')renderTimeline();else if(viewType==='year')renderYear();else renderMonth()}
function renderDay(){
  const items=dayActivities();$('#selectedDateLabel').textContent=prettyDate(selectedDate);$('#daySummary').textContent=items.length?`${items.length} ${items.length===1?'atividade':'atividades'} neste dia`:'Nenhuma atividade registrada ainda';$('#activityDateTitle').textContent=`${selectedDate.getDate()} de ${monthNames[selectedDate.getMonth()]}`;$('#dayTotal').textContent=formatMinutes(dayTotal());
  if(document.activeElement!==$('#notesInput'))$('#notesInput').value=currentDay.notes||'';const reminders=currentDay.reminders||[];
  $('#reminderList').innerHTML=reminders.map((reminder,index)=>`<li><input type="checkbox" data-reminder="${index}" ${reminder.done?'checked':''}><span>${escapeHtml(reminder.text)}</span><button data-del-reminder="${index}">×</button></li>`).join('')||'<li style="color:#a5a69d">Sem lembretes para este dia.</li>';
  renderActivities(items);
}
function renderActivities(items){
  const host=$('#activityGrid'),html=items.map(activity=>{const running=!!activity.started_at,finished=!!activity.completed;return`<article class="activity-card ${running?'running':''} ${finished?'completed':''}" data-activity-id="${activity.id}"><div class="activity-top"><div><h3 class="activity-name"><time class="activity-clock">${activityTime(activity)}</time> · ${escapeHtml(activity.title)}</h3><span class="activity-meta">${activity.target_minutes?`Meta: ${activity.target_minutes} min · `:''}Total: ${formatMinutes(elapsed(activity))}</span></div><span class="activity-badge ${activity.category==='exercise'?'exercise':''}">${activity.category==='exercise'?'Exercício':activity.category==='other'?'Outro':'Estudo'}</span></div><div class="timer">${formatMs(elapsed(activity))}</div><div class="activity-controls"><button class="timer-button ${running?'pause':''}" data-toggle="${activity.id}" ${finished?'disabled':''}>${running?'Ⅱ Pausar':finished?'✓ Salvo':'▶ Iniciar'}</button>${finished?'':`<button class="small-button" data-finish="${activity.id}">Parar e salvar</button>`}<button class="small-button" data-delete-activity="${activity.id}">Excluir</button><span class="activity-total">${running?'Contando':finished?'Registro salvo':'Pronto'}</span></div></article>`}).join('');
  host.innerHTML=html+'<button class="empty-card add-activity-card" data-add="true"><span class="empty-plus">＋</span><strong>Nova atividade</strong><span>Registrar outra atividade neste dia</span></button>';
}
function renderGlobalTimer(){const widget=$('#activeTimerWidget'),active=monthActivities.find(activity=>activity.started_at);if(!active){widget.hidden=true;return}widget.hidden=false;$('#activeTimerName').textContent=active.title;$('#activeTimerValue').textContent=formatMs(elapsed(active))}
function render(){renderCalendar();renderDay();renderGlobalTimer()}
function makeDropTarget(element,onDrop){
  element.addEventListener('dragover',event=>{if(!event.dataTransfer.types.includes('text/event-id'))return;event.preventDefault();element.classList.add('drag-over')});
  element.addEventListener('dragleave',()=>element.classList.remove('drag-over'));
  element.addEventListener('drop',event=>{if(!event.dataTransfer.types.includes('text/event-id'))return;event.preventDefault();element.classList.remove('drag-over');try{onDrop(JSON.parse(event.dataTransfer.getData('text/event-id')))}catch(error){toast('Não foi possível mover o compromisso.')}});
}
document.addEventListener('dragstart',event=>{const chip=event.target.closest('[data-event-id]');if(!chip)return;const item=agendaEvents.find(candidate=>String(candidate.id)===chip.dataset.eventId);if(!item)return;event.dataTransfer.setData('text/event-id',JSON.stringify({id:item.id,occurrence:chip.dataset.occurrence}));event.dataTransfer.effectAllowed='move'});
document.addEventListener('click',event=>{const chip=event.target.closest('[data-event-id]');if(chip){event.stopPropagation();const item=agendaEvents.find(candidate=>String(candidate.id)===chip.dataset.eventId);if(item)openEventDialog(item)}});
document.addEventListener('click',event=>{const chip=event.target.closest('[data-calendar-task-id]');if(chip){event.stopPropagation();openTaskDialog(Number(chip.dataset.calendarTaskId))}});
async function moveEvent(payload,targetDate,targetHour=null){
  const item=agendaEvents.find(candidate=>String(candidate.id)===String(payload.id));if(!item)return;
  if(item.recurrence&&!confirm('Este compromisso é recorrente. Moverá a série inteira e ajustará todas as ocorrências futuras. Continuar?'))return;
  let startTime=item.start_time,endTime=item.end_time;
  if(targetHour!==null){const duration=(Number(item.end_time.slice(0,2))*60+Number(item.end_time.slice(3)))-(Number(item.start_time.slice(0,2))*60+Number(item.start_time.slice(3))),startMinutes=targetHour*60;if(startMinutes+duration>1439){toast('O compromisso não cabe neste horário sem passar para o dia seguinte.');return}startTime=`${String(Math.floor(startMinutes/60)).padStart(2,'0')}:${String(startMinutes%60).padStart(2,'0')}`;const endMinutes=startMinutes+duration;endTime=`${String(Math.floor(endMinutes/60)).padStart(2,'0')}:${String(endMinutes%60).padStart(2,'0')}`}
  const body=eventPayload(item);body.event_date=targetDate;body.start_time=startTime;body.end_time=endTime;
  if(body.recurrence?.until){const parseKey=value=>{const[y,m,d]=value.split('-').map(Number);return new Date(y,m-1,d,12)},dayShift=Math.round((parseKey(targetDate)-parseKey(item.event_date))/86400000);body.recurrence={...body.recurrence,until:keyOf(addDays(parseKey(body.recurrence.until),dayShift))}}
  try{await saveEventRequest(item.id,body);await refresh();toast('Compromisso reagendado.')}catch(error){toast(error.message)}
}
function eventPayload(event){return{title:event.title,description:event.description,event_date:event.event_date,start_time:event.start_time,end_time:event.end_time,category:event.category,priority:event.priority,color:event.color,recurrence:event.recurrence,reminders:event.reminders||[]}}
function openEventDialog(event=null,dateValue=keyOf(selectedDate),timeValue='09:00'){
  const form=$('#eventForm');form.reset();$('#eventId').value=event?event.id:'';$('#eventDialogTitle').textContent=event?'Editar compromisso':'Novo compromisso';$('#eventDate').value=event?event.event_date:dateValue;$('#eventTitle').value=event?event.title:'';$('#eventDescription').value=event?(event.description||''):'';$('#eventStart').value=event?event.start_time:timeValue;$('#eventEnd').value=event?event.end_time:(Number(timeValue.slice(0,2))<23?`${String(Number(timeValue.slice(0,2))+1).padStart(2,'0')}:00`:'23:59');$('#eventCategory').value=event?event.category:'study';$('#eventPriority').value=event?event.priority:'medium';$('#eventColor').value=event?event.color:'#59799b';$('#eventFrequency').value=event&&event.recurrence?event.recurrence.frequency:'';$('#eventInterval').value=event&&event.recurrence?event.recurrence.interval:1;$('#eventUntil').value=event&&event.recurrence?event.recurrence.until||'':'';$('#eventReminders').value=event&&event.reminders?event.reminders.join(', '):'';$('#repeatFields').hidden=!$('#eventFrequency').value;$('#repeatNote').hidden=!$('#eventFrequency').value;$('#eventConflict').hidden=true;$('#deleteEvent').hidden=!event;$('#eventDialog').showModal();$('#eventTitle').focus();
}
function collectEvent(){
  const frequency=$('#eventFrequency').value,reminders=$('#eventReminders').value.split(',').map(value=>value.trim()).filter(Boolean).map(Number);
  if(reminders.some(value=>!Number.isInteger(value)||value<0||value>10080))throw new Error('Informe lembretes em minutos, entre 0 e 10080.');
  return{title:$('#eventTitle').value.trim(),description:$('#eventDescription').value.trim(),event_date:$('#eventDate').value,start_time:$('#eventStart').value,end_time:$('#eventEnd').value,category:$('#eventCategory').value,priority:$('#eventPriority').value,color:$('#eventColor').value,recurrence:frequency?{frequency,interval:Number($('#eventInterval').value)||1,until:$('#eventUntil').value||null}:null,reminders:[...new Set(reminders)]};
}
async function saveEventRequest(id,body,allowConflict=false){
  const response=await fetch(id?`/api/events/${id}`:'/api/events',{method:id?'PATCH':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...body,allow_conflict:allowConflict})}),result=await response.json().catch(()=>({}));
  if(!response.ok){const error=new Error(result.error||'Não foi possível salvar o compromisso.');error.conflicts=result.conflicts||[];throw error}return result.event;
}
$('#eventForm').addEventListener('submit',async event=>{
  event.preventDefault();const id=$('#eventId').value||null;let body;try{body=collectEvent();await saveEventRequest(id,body);$('#eventDialog').close();await refresh();toast(id?'Compromisso atualizado.':'Compromisso salvo.')}catch(error){if(error.conflicts&&error.conflicts.length){const details=error.conflicts.map(item=>`${item.start_time}–${item.end_time}: ${item.title}`).join('\n');$('#eventConflict').textContent=`Conflito de horário com:\n${details}`;$('#eventConflict').hidden=false;if(confirm(`${error.message}\n\n${details}\n\nSalvar mesmo assim?`)){try{await saveEventRequest(id,body,true);$('#eventDialog').close();await refresh();toast('Compromisso salvo com conflito sinalizado.')}catch(retryError){toast(retryError.message)}}}else toast(error.message)}
});
$('#eventCategory').addEventListener('change',()=>{const colors={study:'#59799b',class:'#417a5a',exam:'#b64e42',revision:'#8b66a7',appointment:'#c77c48',other:'#64748b'};$('#eventColor').value=colors[$('#eventCategory').value]});
$('#eventFrequency').addEventListener('change',()=>{$('#repeatFields').hidden=!$('#eventFrequency').value;$('#repeatNote').hidden=!$('#eventFrequency').value});
$('#addEvent').onclick=()=>openEventDialog();$('#closeEventDialog').onclick=()=>$('#eventDialog').close();$('#cancelEvent').onclick=()=>$('#eventDialog').close();
$('#deleteEvent').onclick=async()=>{const id=$('#eventId').value;if(!id||!confirm('Excluir este compromisso e todas as suas ocorrências recorrentes?'))return;try{await api(`events/${id}`,{method:'DELETE'});$('#eventDialog').close();await refresh();toast('Compromisso excluído.')}catch(error){toast(error.message)}};
$('#calendarView').addEventListener('change',()=>{viewType=$('#calendarView').value;refresh().catch(error=>toast(error.message))});
$('#filterCategory').addEventListener('change',renderCalendar);$('#filterPriority').addEventListener('change',renderCalendar);$('#filterSearch').addEventListener('input',renderCalendar);
$('#prevMonth').onclick=()=>navigate(-1);$('#nextMonth').onclick=()=>navigate(1);
function navigate(direction){if(viewType==='day')selectedDate=addDays(selectedDate,direction);else if(viewType==='week')selectedDate=addDays(selectedDate,7*direction);else if(viewType==='year')viewMonth=new Date(viewMonth.getFullYear()+direction,0,1);else viewMonth=new Date(viewMonth.getFullYear(),viewMonth.getMonth()+direction,1);if(viewType==='month')selectedDate=new Date(viewMonth.getFullYear(),viewMonth.getMonth(),Math.min(selectedDate.getDate(),new Date(viewMonth.getFullYear(),viewMonth.getMonth()+1,0).getDate()),12);if(viewType==='day'||viewType==='week')viewMonth=new Date(selectedDate.getFullYear(),selectedDate.getMonth(),1);refresh().catch(error=>toast(error.message))}
$('#todayBtn').onclick=()=>{selectedDate=new Date();selectedDate.setHours(12,0,0,0);viewMonth=new Date(selectedDate.getFullYear(),selectedDate.getMonth(),1);refresh().catch(error=>toast(error.message))};
$('#pauseActiveTimer').onclick=()=>{const active=monthActivities.find(activity=>activity.started_at);if(active)toggleTimer(active.id)};
async function addActivity(title,category,target,taskId=null){const data=await api('activities',{method:'POST',body:JSON.stringify({study_date:keyOf(selectedDate),title,category,target_minutes:target||null,task_id:taskId})});monthActivities.push(data.activity);render();toast('Atividade salva neste computador.');return data.activity}
async function updateActivity(id,patch){const data=await api(`activities/${id}`,{method:'PATCH',body:JSON.stringify(patch)});monthActivities=monthActivities.map(activity=>String(activity.id)===String(id)?data.activity:activity);status('Salvo neste computador');render()}
async function toggleTimer(id){const activity=monthActivities.find(item=>String(item.id)===String(id));if(!activity||activity.completed)return;try{if(activity.started_at)await updateActivity(id,{elapsed_ms:elapsed(activity),started_at:null});else{const running=monthActivities.find(item=>item.started_at);if(running)await updateActivity(running.id,{elapsed_ms:elapsed(running),started_at:null});const startedAt=new Date().toISOString();await updateActivity(id,{started_at:startedAt,first_started_at:activity.first_started_at||startedAt})}toast(activity.started_at?'Pausado; tempo registrado.':'Cronômetro iniciado.')}catch(error){toast(`Falha ao salvar: ${error.message}`)}}
async function finishActivity(id){const activity=monthActivities.find(item=>String(item.id)===String(id));if(!activity)return;try{await updateActivity(id,{elapsed_ms:elapsed(activity),started_at:null,completed:true});toast('Tempo salvo.');$('#activityDialog').showModal()}catch(error){toast(`Falha ao salvar: ${error.message}`)}}
async function deleteActivity(id){const activity=monthActivities.find(item=>String(item.id)===String(id));if(!activity||!confirm(`Excluir “${activity.title}” e seu registro?`))return;try{await api(`activities/${id}`,{method:'DELETE'});monthActivities=monthActivities.filter(item=>String(item.id)!==String(id));render();toast('Atividade removida.')}catch(error){toast(error.message)}}
$('#notesInput').addEventListener('input',()=>{notesDraft={study_date:keyOf(selectedDate),notes:$('#notesInput').value,reminders:[...(currentDay.reminders||[])]};$('#notesSaveStatus').textContent='Não salvo';$('#notesSaveStatus').className='pending';clearTimeout(notesSaveTimer);status('Alterações pendentes');notesSaveTimer=setTimeout(()=>saveNotesDraft(false),700)});
$('#notesInput').addEventListener('blur',()=>{if(notesDraft)saveNotesDraft(false)});$('#saveNotes').addEventListener('click',()=>saveNotesDraft(true));
async function saveDay(patch){currentDay=await api('days',{method:'POST',body:JSON.stringify({study_date:keyOf(selectedDate),notes:patch.notes??currentDay.notes??'',reminders:patch.reminders??currentDay.reminders??[]})});status('Salvo neste computador')}
async function saveNotesDraft(showMessage){if(!notesDraft||notesSaving)return;clearTimeout(notesSaveTimer);const draft=notesDraft,button=$('#saveNotes'),label=$('#notesSaveStatus');notesSaving=true;button.disabled=true;label.textContent='Salvando…';try{await saveDay({notes:draft.notes,reminders:draft.reminders});if(notesDraft===draft){notesDraft=null;label.textContent='Salvo neste computador';label.className='';if(showMessage)toast('Anotação salva.')}}catch(error){label.textContent='Não foi possível salvar';label.className='failed';if(showMessage)toast(error.message)}finally{notesSaving=false;button.disabled=false;if(notesDraft&&notesDraft!==draft)saveNotesDraft(false)}}
$('#addReminder').addEventListener('click',async()=>{const text=$('#reminderInput').value.trim();if(!text)return;const reminders=[...(currentDay.reminders||[]),{text,done:false}];$('#reminderInput').value='';try{await saveDay({reminders});renderDay()}catch(error){toast(`Falha ao salvar: ${error.message}`)}});
$('#reminderInput').addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();$('#addReminder').click()}});
$('#reminderList').addEventListener('change',async event=>{if(!event.target.matches('[data-reminder]'))return;const reminders=[...(currentDay.reminders||[])];reminders[Number(event.target.dataset.reminder)].done=event.target.checked;try{await saveDay({reminders})}catch(error){toast(error.message)}});
$('#reminderList').addEventListener('click',async event=>{const button=event.target.closest('[data-del-reminder]');if(!button)return;const reminders=[...(currentDay.reminders||[])];reminders.splice(Number(button.dataset.delReminder),1);try{await saveDay({reminders});renderDay()}catch(error){toast(error.message)}});
$('#addFirstActivity').onclick=()=>$('#activityDialog').showModal();$('#activityGrid').addEventListener('click',async event=>{const toggle=event.target.closest('[data-toggle]'),finish=event.target.closest('[data-finish]'),del=event.target.closest('[data-delete-activity]');if(toggle)await toggleTimer(toggle.dataset.toggle);if(finish)await finishActivity(finish.dataset.finish);if(del)await deleteActivity(del.dataset.deleteActivity);if(event.target.closest('[data-add]'))$('#activityDialog').showModal()});
$('#activityForm').addEventListener('submit',async event=>{event.preventDefault();const title=$('#activityName').value.trim();if(!title)return;try{await addActivity(title,$('#activityKind').value,Number($('#activityTarget').value));$('#activityDialog').close();event.target.reset()}catch(error){toast(`Falha ao salvar: ${error.message}`)}});$('#closeDialog').onclick=()=>$('#activityDialog').close();$('#cancelDialog').onclick=()=>$('#activityDialog').close();
function tickTimers(){for(const card of document.querySelectorAll('[data-activity-id]')){const activity=monthActivities.find(item=>String(item.id)===card.dataset.activityId);if(!activity)continue;card.querySelector('.timer').textContent=formatMs(elapsed(activity));card.querySelector('.activity-meta').textContent=`${activity.target_minutes?`Meta: ${activity.target_minutes} min · `:''}Total: ${formatMinutes(elapsed(activity))}`}$('#dayTotal').textContent=formatMinutes(dayTotal());renderGlobalTimer()}
async function boot(){try{$('#loading').hidden=true;$('#authScreen').hidden=true;$('#app').hidden=false;await refresh()}catch(error){status('Erro ao abrir o banco local',true);toast(error.message)}}
setInterval(tickTimers,1000);
boot();


let taskView='today',taskLists=[],taskItems=[],taskFilterTimer=null;
const priorityNames={low:'Baixa',medium:'Média',high:'Alta',urgent:'Urgente'};
const localToday=()=>{const d=new Date();return keyOf(d)};
const localDateLabel=value=>value?new Intl.DateTimeFormat('pt-BR',{day:'2-digit',month:'short',year:'numeric'}).format(new Date(`${value}T12:00:00`)):'';
async function loadTaskLists(){const result=await api('lists');taskLists=result.lists||[];renderTaskListOptions();renderManagedLists()}
function renderTaskListOptions(){
  for(const id of ['taskList','taskListFilter','habitList']){const select=$(`#${id}`),selected=select.value;select.innerHTML=id==='taskList'?'<option value="">Caixa de entrada</option>':id==='habitList'?'<option value="">Sem curso vinculado</option>':'<option value="">Todos</option>';select.innerHTML+=taskLists.map(list=>`<option value="${list.id}">${escapeHtml(list.name)}${list.kind==='course'?' · curso':''}</option>`).join('');if([...select.options].some(option=>option.value===selected))select.value=selected}
}
function renderManagedLists(){const host=$('#listManagerRows');host.innerHTML=taskLists.map(list=>`<div class="managed-list"><span>${escapeHtml(list.name)}${list.kind==='course'?' · curso':''}</span><button type="button" data-rename-list="${list.id}" aria-label="Renomear ${escapeHtml(list.name)}">Editar</button><button type="button" data-delete-list="${list.id}" aria-label="Excluir ${escapeHtml(list.name)}">×</button></div>`).join('')||'<span class="muted">Crie listas para organizar seus estudos.</span>'}
function taskDateText(task){if(!task.due_date)return task.list_name?'Sem data':'Caixa de entrada';return `${localDateLabel(task.due_date)}${task.due_time?` · ${task.due_time}`:''}`}
function taskRowMarkup(task){
  const checks=task.checklist||[],checked=checks.filter(item=>item.done).length;
  return `<article class="task-row ${task.completed?'completed':''}" data-task-row="${task.id}"><input type="checkbox" data-task-complete="${task.id}" ${task.completed?'checked':''} aria-label="${task.completed?'Reabrir':'Concluir'} ${escapeHtml(task.title)}"><div><button type="button" class="task-row-title" data-task-edit="${task.id}">${escapeHtml(task.title)}</button><div class="task-row-meta">${escapeHtml(task.list_name||'Caixa de entrada')} · ${taskDateText(task)} · <span class="task-priority ${task.priority}">${priorityNames[task.priority]||'Média'}</span>${task.recurrence?' · Repete':''}${checks.length?` · ${checked}/${checks.length} itens`:''}</div></div><div class="task-row-actions">${task.completed?'':`<button type="button" data-task-focus="${task.id}">Foco</button>`}<button type="button" data-task-edit="${task.id}">Editar</button><button type="button" data-task-delete="${task.id}">Excluir</button></div>${checks.length?`<div class="task-checklist-preview">${checks.map((item,index)=>`<label><input type="checkbox" data-task-check="${task.id}" data-check-index="${index}" ${item.done?'checked':''}>${escapeHtml(item.text)}</label>`).join('')}</div>`:''}</article>`
}
function renderTaskGroups(tasks){
  const host=$('#taskGroups'),today=localToday();let groups=[];
  if(taskView==='today'){groups=[['Atrasadas',tasks.filter(task=>task.due_date&&task.due_date<today)],['Hoje',tasks.filter(task=>task.due_date===today)]]}
  else if(taskView==='next7')groups=[['Próximos 7 dias',tasks]];
  else if(taskView==='inbox')groups=[['Caixa de entrada',tasks]];
  else if(taskView==='completed')groups=[['Concluídas',tasks]];
  else if(taskView==='overdue')groups=[['Atrasadas',tasks]];
  else groups=[['Todas as tarefas',tasks]];
  host.innerHTML=groups.map(([label,items])=>`<section class="task-group"><h2>${label}<span class="task-group-count">${items.length}</span></h2>${items.map(taskRowMarkup).join('')||`<div class="task-empty">${label==='Atrasadas'?'Nenhuma tarefa atrasada.':'Nenhuma tarefa nesta visualização.'}</div>`}</section>`).join('');
}
async function refreshTaskPage(){
  try{
    await loadTaskLists();const params=new URLSearchParams({view:taskView});
    if($('#taskSearch').value.trim())params.set('q',$('#taskSearch').value.trim());
    if($('#taskListFilter').value)params.set('list_id',$('#taskListFilter').value);
    if($('#taskPriorityFilter').value)params.set('priority',$('#taskPriorityFilter').value);
    if($('#taskStatusFilter').value)params.set('status',$('#taskStatusFilter').value);
    const result=await api(`tasks?${params}`);taskItems=result.tasks||[];renderTaskGroups(taskItems);
  }catch(error){$('#taskGroups').innerHTML=`<div class="task-empty">Não foi possível carregar as tarefas: ${escapeHtml(error.message)}</div>`}
}
function showMainPage(pageId){for(const id of ['agendaPage','tasksPage','habitsPage','summaryPage'])$(`#${id}`).hidden=id!==pageId;document.querySelectorAll('[data-main-page]').forEach(button=>button.classList.toggle('active',button.dataset.mainPage===pageId));if(pageId==='tasksPage')refreshTaskPage();if(pageId==='habitsPage')refreshHabitsPage();if(pageId==='summaryPage')refreshWeeklySummary()}
document.querySelectorAll('[data-main-page]').forEach(button=>button.addEventListener('click',()=>showMainPage(button.dataset.mainPage)));
document.querySelectorAll('[data-task-view]').forEach(button=>button.addEventListener('click',()=>{taskView=button.dataset.taskView;document.querySelectorAll('[data-task-view]').forEach(item=>item.classList.toggle('selected',item===button));refreshTaskPage()}));
$('#taskSearch').addEventListener('input',()=>{clearTimeout(taskFilterTimer);taskFilterTimer=setTimeout(refreshTaskPage,180)});
$('#taskListFilter').addEventListener('change',refreshTaskPage);$('#taskPriorityFilter').addEventListener('change',refreshTaskPage);$('#taskStatusFilter').addEventListener('change',refreshTaskPage);
$('#quickTaskForm').addEventListener('submit',async event=>{event.preventDefault();const input=$('#quickTaskTitle'),title=input.value.trim();if(!title)return;try{await api('tasks',{method:'POST',body:JSON.stringify({title})});input.value='';await refreshTaskPage();await refresh();toast('Tarefa adicionada à Caixa de entrada.')}catch(error){toast(`Não foi possível criar a tarefa: ${error.message}`)}});
$('#openTaskDialog').addEventListener('click',()=>openTaskDialog());
function openTaskDialog(id=null,presetDate=null){
  const task=id?([...taskItems,...monthTasks].find(item=>String(item.id)===String(id))):null,form=$('#taskForm');form.reset();
  $('#taskId').value=task?task.id:'';$('#taskDialogTitle').textContent=task?'Editar tarefa':'Nova tarefa';$('#taskTitle').value=task?.title||'';$('#taskDescription').value=task?.description||'';$('#taskDueDate').value=task?.due_date||presetDate||'';$('#taskDueTime').value=task?.due_time||'';$('#taskPriority').value=task?.priority||'medium';$('#taskReminder').value=task?.reminder_minutes??'';$('#taskChecklist').value=(task?.checklist||[]).map(item=>item.text).join('\n');$('#taskRecurrence').value=task?.recurrence?.frequency||'';
  renderTaskListOptions();$('#taskList').value=task?.list_id?String(task.list_id):'';
  const days=task?.recurrence?.days||[];document.querySelectorAll('#taskWeekdays input').forEach(box=>box.checked=days.includes(Number(box.value)));
  $('#taskWeekdays').hidden=$('#taskRecurrence').value!=='weekly';$('#taskEditScopeLabel').hidden=!(task&&task.series_id);$('#taskEditScope').value='one';$('#deleteTask').hidden=!task;$('#taskDialog').showModal();$('#taskTitle').focus();
}
$('#taskRecurrence').addEventListener('change',()=>{$('#taskWeekdays').hidden=$('#taskRecurrence').value!=='weekly'});
$('#taskForm').addEventListener('submit',async event=>{
  event.preventDefault();const id=$('#taskId').value||null,frequency=$('#taskRecurrence').value,dueDate=$('#taskDueDate').value;
  const recurrence=frequency?{frequency,interval:1,days:frequency==='weekly'?[...document.querySelectorAll('#taskWeekdays input:checked')].map(box=>Number(box.value)):undefined}:null;
  const checklistText=$('#taskChecklist').value.split(/\r?\n/).map(text=>text.trim()).filter(Boolean),existing=id?([...taskItems,...monthTasks].find(item=>String(item.id)===String(id))?.checklist||[]):[];
  const body={title:$('#taskTitle').value.trim(),description:$('#taskDescription').value,list_id:$('#taskList').value||null,due_date:dueDate||null,due_time:$('#taskDueTime').value||null,priority:$('#taskPriority').value,recurrence,reminder_minutes:$('#taskReminder').value===''?null:Number($('#taskReminder').value),checklist:checklistText.map((text,index)=>({text,done:existing[index]?.done||false}))};
  if(id)body.scope=$('#taskEditScope').value;
  try{await api(id?`tasks/${id}`:'tasks',{method:id?'PATCH':'POST',body:JSON.stringify(body)});$('#taskDialog').close();await refreshTaskPage();await refresh();toast(id?'Tarefa atualizada.':'Tarefa salva.')}catch(error){toast(`Não foi possível salvar: ${error.message}`)}
});
$('#closeTaskDialog').onclick=()=>$('#taskDialog').close();$('#cancelTask').onclick=()=>$('#taskDialog').close();
$('#deleteTask').addEventListener('click',async()=>{const id=$('#taskId').value,task=[...taskItems,...monthTasks].find(item=>String(item.id)===String(id));if(!task)return;let scope='one';if(task.series_id&&confirm('Excluir esta ocorrência e as futuras? Se escolher Cancelar, somente esta ocorrência será excluída.'))scope='future';else if(!confirm('Excluir esta tarefa?'))return;try{await api(`tasks/${id}?scope=${scope}`,{method:'DELETE'});$('#taskDialog').close();await refreshTaskPage();await refresh();toast('Tarefa excluída.')}catch(error){toast(error.message)}});
$('#listForm').addEventListener('submit',async event=>{event.preventDefault();try{await api('lists',{method:'POST',body:JSON.stringify({name:$('#listName').value.trim(),kind:$('#listKind').value})});$('#listName').value='';await refreshTaskPage();toast('Lista ou curso criado.')}catch(error){toast(error.message)}});
$('#listManagerRows').addEventListener('click',async event=>{
  const rename=event.target.closest('[data-rename-list]'),remove=event.target.closest('[data-delete-list]');if(rename){const list=taskLists.find(item=>String(item.id)===rename.dataset.renameList),name=prompt('Nome da lista ou curso:',list?.name||'');if(name?.trim()){try{await api(`lists/${list.id}`,{method:'PATCH',body:JSON.stringify({name:name.trim()})});await refreshTaskPage()}catch(error){toast(error.message)}}}
  if(remove){const list=taskLists.find(item=>String(item.id)===remove.dataset.deleteList);if(list&&confirm(`Excluir “${list.name}”? As tarefas serão mantidas na Caixa de entrada.`)){try{await api(`lists/${list.id}`,{method:'DELETE'});await refreshTaskPage();await refresh()}catch(error){toast(error.message)}}}
});
$('#taskGroups').addEventListener('click',async event=>{
  const focus=event.target.closest('[data-task-focus]'),edit=event.target.closest('[data-task-edit]'),remove=event.target.closest('[data-task-delete]');
  if(focus){await startTaskFocus(Number(focus.dataset.taskFocus));return}
  if(edit){openTaskDialog(Number(edit.dataset.taskEdit));return}
  if(remove){const id=Number(remove.dataset.taskDelete),task=taskItems.find(item=>item.id===id);if(task&&confirm(`Excluir “${task.title}”?`)){try{await api(`tasks/${id}`,{method:'DELETE'});await refreshTaskPage();await refresh()}catch(error){toast(error.message)}}}
});
async function startTaskFocus(taskId){
  const task=taskItems.find(item=>item.id===taskId)||monthTasks.find(item=>item.id===taskId);if(!task)return;
  showMainPage('agendaPage');const now=new Date();selectedDate=atNoon(now);viewMonth=new Date(now.getFullYear(),now.getMonth(),1);viewType='day';$('#calendarView').value='day';
  try{await refresh();const activity=await addActivity(task.title,'study',null,task.id);await toggleTimer(activity.id);document.querySelector('#activitiesSection').scrollIntoView({behavior:'smooth',block:'start'})}catch(error){toast(`Não foi possível iniciar o foco: ${error.message}`)}
}
$('#taskGroups').addEventListener('change',async event=>{
  const complete=event.target.closest('[data-task-complete]'),check=event.target.closest('[data-task-check]');
  if(complete){const id=Number(complete.dataset.taskComplete);try{const result=await api(`tasks/${id}`,{method:'PATCH',body:JSON.stringify({completed:complete.checked})});await refreshTaskPage();await refresh();toast(result.next_task&&complete.checked?`Concluída. Próxima ocorrência: ${localDateLabel(result.next_task.due_date)}.`:complete.checked?'Tarefa concluída.':'Tarefa reaberta.')}catch(error){complete.checked=!complete.checked;toast(error.message)}}
  if(check){const id=Number(check.dataset.taskCheck),index=Number(check.dataset.checkIndex),task=taskItems.find(item=>item.id===id);if(!task)return;const checklist=task.checklist.map((item,i)=>i===index?{...item,done:check.checked}:item);try{await api(`tasks/${id}`,{method:'PATCH',body:JSON.stringify({checklist})});await refreshTaskPage()}catch(error){toast(error.message)}}
});
let reminderPollBusy=false;
async function pollTaskReminders(){if(reminderPollBusy)return;reminderPollBusy=true;try{const result=await api('reminders/due');for(const task of result.tasks||[])toast(`Lembrete: ${task.title}${task.due_time?` · ${task.due_time}`:''}`)}catch{}finally{reminderPollBusy=false}}
setInterval(pollTaskReminders,30000);setTimeout(pollTaskReminders,2000);


function isoWeekKey(date){const d=new Date(Date.UTC(date.getFullYear(),date.getMonth(),date.getDate()));d.setUTCDate(d.getUTCDate()+4-(d.getUTCDay()||7));const yearStart=new Date(Date.UTC(d.getUTCFullYear(),0,1));const week=Math.ceil((((d-yearStart)/86400000)+1)/7);return `${d.getUTCFullYear()}-W${String(week).padStart(2,'0')}`}
function weekBounds(value){const match=/^(\d{4})-W(\d{2})$/.exec(value||'');if(!match)return null;const year=Number(match[1]),week=Number(match[2]),jan4=new Date(year,0,4,12),monday=new Date(jan4);monday.setDate(jan4.getDate()-((jan4.getDay()+6)%7)+7*(week-1));return{start:keyOf(monday),end:keyOf(addDays(monday,6))}}
async function refreshHabitsPage(){
  try{await loadTaskLists();const day=$('#habitDate').value||localToday(),result=await api(`habits?date=${day}`);$('#habitListRows').innerHTML=(result.habits||[]).map(habit=>`<article class="habit-row"><input type="checkbox" data-habit-done="${habit.id}" ${habit.completed?'checked':''} aria-label="Marcar ${escapeHtml(habit.name)} como concluído"><div class="habit-row-main"><div class="habit-row-name">${escapeHtml(habit.name)}</div><div class="habit-row-meta">${escapeHtml(habit.list_name||'Sem curso vinculado')} · ${habit.weekdays.map(day=>['Seg','Ter','Qua','Qui','Sex','Sáb','Dom'][day]).join(', ')}</div></div><button type="button" data-habit-edit="${habit.id}">Editar</button><button type="button" data-habit-delete="${habit.id}">Excluir</button></article>`).join('')||'<div class="task-empty">Nenhum hábito programado para este dia.</div>'}catch(error){$('#habitListRows').innerHTML=`<div class="task-empty">Não foi possível carregar os hábitos: ${escapeHtml(error.message)}</div>`}
}
$('#habitDate').value=localToday();$('#habitDate').addEventListener('change',refreshHabitsPage);
$('#habitForm').addEventListener('submit',async event=>{event.preventDefault();const id=$('#habitId').value,weekdays=[...document.querySelectorAll('#habitWeekdays input:checked')].map(box=>Number(box.value));const body={name:$('#habitName').value.trim(),list_id:$('#habitList').value||null,weekdays};try{await api(id?`habits/${id}`:'habits',{method:id?'PATCH':'POST',body:JSON.stringify(body)});event.target.reset();$('#habitId').value='';$('#habitDate').value=localToday();await refreshHabitsPage();toast(id?'Hábito atualizado.':'Hábito criado.')}catch(error){toast(error.message)}});
$('#habitListRows').addEventListener('change',async event=>{const box=event.target.closest('[data-habit-done]');if(!box)return;try{await api(`habits/${box.dataset.habitDone}/log`,{method:'POST',body:JSON.stringify({habit_date:$('#habitDate').value,completed:box.checked})})}catch(error){box.checked=!box.checked;toast(error.message)}});
$('#habitListRows').addEventListener('click',async event=>{const edit=event.target.closest('[data-habit-edit]'),remove=event.target.closest('[data-habit-delete]');if(edit){const result=await api(`habits?date=${$('#habitDate').value}`),habit=result.habits.find(item=>String(item.id)===edit.dataset.habitEdit);if(!habit)return;$('#habitId').value=habit.id;$('#habitName').value=habit.name;await loadTaskLists();$('#habitList').value=habit.list_id?String(habit.list_id):'';document.querySelectorAll('#habitWeekdays input').forEach(box=>box.checked=habit.weekdays.includes(Number(box.value)));$('#habitName').focus();return}if(remove&&confirm('Excluir este hábito e seus registros diários?')){try{await api(`habits/${remove.dataset.habitDelete}`,{method:'DELETE'});await refreshHabitsPage()}catch(error){toast(error.message)}}});
const summaryInput=$('#summaryWeek');summaryInput.value=isoWeekKey(new Date());summaryInput.addEventListener('change',refreshWeeklySummary);
async function refreshWeeklySummary(){const range=weekBounds(summaryInput.value);if(!range)return;try{const result=await api(`summary?start=${range.start}&end=${range.end}`);$('#summaryCompleted').textContent=result.total_completed;$('#summaryFocus').textContent=String(result.total_focus_minutes);$('#summaryTaskRows').innerHTML=result.completed.map(item=>`<div class="summary-row"><span>${escapeHtml(item.name)}</span><span>${item.count}</span></div>`).join('')||'<div class="task-empty">Ainda não há tarefas concluídas nesta semana.</div>';$('#summaryFocusRows').innerHTML=result.focus.map(item=>`<div class="summary-row"><span>${escapeHtml(item.name)}</span><span>${item.minutes} min</span></div>`).join('')||'<div class="task-empty">Ainda não há sessões de foco nesta semana.</div>'}catch(error){$('#summaryTaskRows').innerHTML=`<div class="task-empty">Não foi possível carregar o resumo: ${escapeHtml(error.message)}</div>`}}
