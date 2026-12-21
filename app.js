const $ = id => document.getElementById(id);
const STORE_KEY = "zona_razvitiya_v2_history";
let scenarios = [], active = null, history = [], busy = false, activeFilter = "Все";
let appHistory = loadHistory();

function loadHistory(){try{return JSON.parse(localStorage.getItem(STORE_KEY)||"[]")}catch{return []}}
function saveHistory(){localStorage.setItem(STORE_KEY,JSON.stringify(appHistory.slice(0,60)));updateDashboard()}
function escapeHtml(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
async function api(path, body){
  const r=await fetch(path,{method:body?"POST":"GET",headers:{"Content-Type":"application/json"},body:body?JSON.stringify(body):undefined});
  let data={};try{data=await r.json()}catch{}
  if(!r.ok)throw new Error(data.detail||"Ошибка сервера");return data;
}
function navigate(view){
  document.querySelectorAll(".view").forEach(x=>x.classList.toggle("active-view",x.id==="view-"+view));
  document.querySelectorAll(".nav-item").forEach(x=>x.classList.toggle("active",x.dataset.view===view));
  const names={home:"Обзор",training:"Диалог с учеником",practice:"Практикум",strategies:"Речевые стратегии",results:"Мои результаты"};
  $("crumb").textContent=names[view]||"Обзор";$("sidebar").classList.remove("open");
  if(view==="results")renderResults();if(view==="practice")renderPractice();if(view==="home")updateDashboard();
  window.scrollTo({top:0,behavior:"smooth"});
}
document.querySelectorAll("[data-view]").forEach(el=>el.addEventListener("click",e=>{e.preventDefault();navigate(el.dataset.view)}));
$("menuToggle").onclick=()=>$("sidebar").classList.toggle("open");

async function init(){
  try{scenarios=await api("/api/scenarios");renderScenarios();$("scenarioCount").textContent=scenarios.length+" сценария"}
  catch(e){$("scenarioList").innerHTML='<div class="empty-state">Не удалось загрузить сценарии. Обновите страницу или проверьте доступность сервера.</div>'}
  renderPractice();renderStrategies();updateDashboard();
}
function renderScenarios(){
  const filtered=scenarios.filter(s=>activeFilter==="Все"||s.subject===activeFilter);
  $("scenarioList").innerHTML=filtered.map(s=>`<article class="scenario-card"><div class="scenario-badge ${s.subject==="Литература"?"literature":""}">${s.subject==="Литература"?"Л":"Р"}</div><div class="scenario-copy"><small>${escapeHtml(s.subject.toUpperCase())} · ${escapeHtml(s.grade)}</small><b>${escapeHtml(s.title)}</b><p>${escapeHtml(s.topic)}</p></div><button class="scenario-start" data-start="${escapeHtml(s.id)}">Начать ↗</button></article>`).join("")||'<div class="empty-state">Для этого предмета пока нет сценариев.</div>';
  document.querySelectorAll("[data-start]").forEach(b=>b.onclick=()=>startScenario(b.dataset.start));
}
document.querySelectorAll(".filter-chip").forEach(b=>b.onclick=()=>{activeFilter=b.dataset.filter;document.querySelectorAll(".filter-chip").forEach(x=>x.classList.toggle("selected",x===b));renderScenarios()});
function startScenario(id){
  active=scenarios.find(s=>s.id===id);if(!active)return;
  history=[];busy=false;$("meta").textContent=`${active.subject} · ${active.grade} · ${active.topic}`;$("title").textContent=active.title;$("task").textContent=active.opening;
  $("chat").innerHTML="";bubble("student",active.opening);$("turnCount").textContent="1 реплика";
  $("scenarioPicker").classList.add("hidden");$("trainingRoom").classList.remove("hidden");$("report").classList.add("hidden");
  navigate("training");$("reply").focus();
}
function bubble(role,text){
  const el=document.createElement("div");el.className="bubble "+(role==="teacher"?"teacher":"student");
  const label=document.createElement("span");label.className="bubble-label";label.textContent=role==="teacher"?"ВЫ":"УЧЕНИК";
  const body=document.createElement("span");body.textContent=text;el.append(label,body);$("chat").appendChild(el);$("chat").scrollTop=$("chat").scrollHeight;
}
$("backToScenarios").onclick=()=>{$("trainingRoom").classList.add("hidden");$("scenarioPicker").classList.remove("hidden")};
$("reply").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();$("replyForm").requestSubmit()}});
$("replyForm").onsubmit=async e=>{
  e.preventDefault();if(busy||!active)return;const text=$("reply").value.trim();if(!text)return;
  busy=true;$("send").disabled=true;$("reply").value="";history.push({role:"teacher",content:text});bubble("teacher",text);
  $("waiting").classList.remove("hidden");$("turnCount").textContent=history.length+" реплик";
  try{const result=await api("/api/chat",{scenario_id:active.id,history:history.slice(0,-1),teacher_message:text});history.push({role:"student",content:result.student_message});bubble("student",result.student_message);$("turnCount").textContent=history.length+" реплик"}
  catch(err){history.pop();bubble("student","Не удалось получить ответ: "+err.message+" Попробуйте отправить реплику ещё раз.");}
  finally{$("waiting").classList.add("hidden");busy=false;$("send").disabled=false;$("reply").focus()}
};
$("finish").onclick=async()=>{
  if(!active||history.length<2){alert("Проведите хотя бы один обмен репликами перед оцениванием.");return}
  $("finish").disabled=true;$("finish").textContent="Анализирую…";
  try{const result=await api("/api/evaluate",{scenario_id:active.id,history});renderReport(result);$("trainingRoom").classList.add("hidden");$("report").classList.remove("hidden");if(result.scores){appHistory.unshift({type:"dialogue",title:active.title,subject:active.subject,date:new Date().toISOString(),score:result.total,scenarioId:active.id});saveHistory()}}
  catch(e){alert(e.message)}
  finally{$("finish").disabled=false;$("finish").innerHTML='Завершить и оценить <span>↗</span>'}
};
function renderReport(data){
  const root=$("reportBody");root.innerHTML="";
  if(data.scores){
    const total=document.createElement("div");total.className="total-score";total.innerHTML=`<strong>${Number(data.total)||0}<small style="font:14px Manrope;color:#8293a1">/100</small></strong><span>Итоговая оценка педагогического диалога</span>`;root.appendChild(total);
    data.scores.forEach(s=>{const row=document.createElement("div");row.className="score";const a=document.createElement("div");a.innerHTML=`<div class="score-title">${escapeHtml(s.criterion)}</div><div class="score-comment">${escapeHtml(s.comment)}</div>`;const b=document.createElement("b");b.textContent=s.score+"/"+s.max;row.append(a,b);root.appendChild(row)});
  }else if(data.raw_feedback){const p=document.createElement("p");p.textContent=data.note||"Ответ модели не удалось обработать.";root.appendChild(p);const pre=document.createElement("pre");pre.textContent=data.raw_feedback;root.appendChild(pre)}
  const addList=(title,items)=>{if(!items?.length)return;const box=document.createElement("div");box.className="feedback";const h=document.createElement("b");h.textContent=title;box.appendChild(h);const ul=document.createElement("ul");items.forEach(t=>{const li=document.createElement("li");li.textContent=t;ul.appendChild(li)});box.appendChild(ul);root.appendChild(box)};
  addList("Сильные стороны",data.strengths);addList("Что можно улучшить",data.improvements);
  if(data.next_step){const p=document.createElement("p");p.className="next-step";p.textContent="Следующий шаг: "+data.next_step;root.appendChild(p)}
}
$("again").onclick=()=>{$("report").classList.add("hidden");$("scenarioPicker").classList.remove("hidden");navigate("training")};
$("newFromReport").onclick=()=>{$("report").classList.add("hidden");$("scenarioPicker").classList.remove("hidden");navigate("home")};

const cases=[
 {title:"Ученик не может начать решение",subject:"Русский язык · 7 класс",situation:"Ученик правильно находит причастие, но не понимает, какие слова входят в причастный оборот. Он говорит: «Я вижу причастие, но не знаю, где остановиться».",options:["Сразу назвать границы оборота и попросить переписать правило.","Уточнить, от какого слова зависит причастие, и предложить задать вопрос к зависимым словам.","Сказать, что это лёгкая тема, и попросить быть внимательнее."],correct:1,explain:"Уточняющий вопрос помогает выявить конкретный пробел и направляет ученика к анализу синтаксической связи. Готовый ответ не развивает способ действия."},
 {title:"Пересказ вместо анализа героя",subject:"Литература · 8 класс",situation:"При характеристике героя ученик подробно пересказывает сюжет, но не может назвать черту характера и подтвердить её текстом.",options:["Остановить пересказ и продиктовать готовую характеристику героя.","Попросить выбрать один поступок героя, объяснить его мотив и сделать вывод о черте характера.","Сказать, что пересказ не относится к заданию, и перейти к другому ученику."],correct:1,explain:"Переход от конкретного поступка к мотиву и выводу создаёт опору для анализа. Учитель сохраняет за учеником авторство рассуждения."},
 {title:"Ученик боится ошибиться",subject:"Русский язык · 7 класс",situation:"Ученик начинает отвечать, несколько раз замолкает и говорит: «Я, наверное, опять неправильно скажу».",options:["Ответить: «Не бойся, здесь всё элементарно».","Сказать: «Попробуй начать с того, что тебе уже понятно. Мы вместе проверим ход мысли».","Попросить другого ученика ответить вместо него."],correct:1,explain:"Поддерживающая реплика снижает страх ошибки и предлагает посильную точку входа. Важно не обесценивать затруднение и не лишать ученика возможности попробовать."},
 {title:"Ученик получил неверный результат",subject:"Русский язык · 8 класс",situation:"Ученик выполнил разбор сложного предложения, но неверно определил границы частей. При этом он правильно нашёл грамматические основы.",options:["Указать на ошибку и объяснить всё решение заново.","Попросить показать, по какому признаку он разделил предложение, и сопоставить этот признак с грамматическими основами.","Поставить низкую оценку, поскольку итог неверный."],correct:1,explain:"Вопрос о способе действия позволяет обнаружить источник ошибки. Правильно найденные основы становятся опорой для самостоятельной коррекции."},
 {title:"Два ученика перебивают друг друга",subject:"Литература · 9 класс",situation:"Во время обсуждения произведения два ученика спорят, повышают голос и не дают друг другу закончить мысль.",options:["Повысить голос и потребовать немедленно замолчать.","Спокойно остановить спор, установить очередь высказываний и попросить каждого привести текстовый аргумент.","Не вмешиваться: спор означает активность класса."],correct:1,explain:"Спокойная, но твёрдая организация очередности возвращает диалог в учебное русло. Требование аргументировать позицию переводит спор в предметное обсуждение."}
];
function renderPractice(){
  $("practiceList").innerHTML=cases.map((c,i)=>{const done=appHistory.some(x=>x.type==="case"&&x.caseIndex===i);return `<article class="practice-card" data-case-card="${i}"><div class="practice-card-head"><span class="case-label">СИТУАЦИЯ 0${i+1} · ${escapeHtml(c.subject.toUpperCase())}</span>${done?'<span class="case-status">Разобрано</span>':'<span class="case-status" style="background:#f0f2f5;color:#8995a1">Не пройдено</span>'}</div><h3>${escapeHtml(c.title)}</h3><p class="practice-situation">${escapeHtml(c.situation)}</p><div class="choice-list">${c.options.map((o,j)=>`<label class="choice"><input type="radio" name="case${i}" value="${j}"><span>${escapeHtml(o)}</span></label>`).join("")}</div><button class="btn btn-primary practice-submit" data-check="${i}">Проверить решение</button><div class="case-feedback" id="caseFeedback${i}"></div></article>`}).join("");
  document.querySelectorAll("[data-check]").forEach(b=>b.onclick=()=>checkCase(Number(b.dataset.check)));
  updatePracticeStats();
}
function checkCase(i){
  const selected=document.querySelector(`input[name="case${i}"]:checked`);if(!selected){alert("Выберите один вариант решения.");return}
  const c=cases[i],correct=Number(selected.value)===c.correct,fb=$("caseFeedback"+i);fb.classList.add("visible");
  fb.innerHTML=`<b>${correct?"Верное решение":"Стоит пересмотреть выбор"}</b><p>${escapeHtml(c.explain)}</p>`;
  const exists=appHistory.some(x=>x.type==="case"&&x.caseIndex===i);
  if(!exists){appHistory.unshift({type:"case",caseIndex:i,title:c.title,subject:c.subject,date:new Date().toISOString(),score:correct?1:0});saveHistory()}
  const card=document.querySelector(`[data-case-card="${i}"] .case-status`);if(card){card.textContent="Разобрано";card.style.background="#edf4f0";card.style.color="#6d927f"}
  updatePracticeStats();
}
function updatePracticeStats(){const n=appHistory.filter(x=>x.type==="case").length;$("practiceSolved").textContent=n;$("practiceProgress").style.width=(n/cases.length*100)+"%"}
const strategies=[
 ["01","Диагностический вопрос","Помогает выяснить, на каком этапе возникло затруднение, прежде чем предлагать помощь.","«Что именно тебе сейчас непонятно: само правило или как применить его в этом предложении?»"],
 ["02","Уточнение хода мысли","Позволяет увидеть логику ученика и обнаружить ошибочный шаг, не оценивая ответ преждевременно.","«Расскажи, как ты пришёл к этому выводу. На что опирался?»"],
 ["03","Направляющая подсказка","Сужает область поиска, но оставляет ученику возможность самостоятельно выполнить действие.","«Посмотри на грамматическую основу. Как она может помочь определить границы частей?»"],
 ["04","Опора на известное","Связывает новую задачу с уже освоенным способом действия или знакомым примером.","«Вспомни похожий пример, который мы разбирали. Что в этих случаях общего?»"],
 ["05","Пауза и время на ответ","Даёт ученику возможность сформулировать мысль без давления и постоянного вмешательства учителя.","«Не торопись. Подумай и скажи, с какого шага ты хотел бы начать»."],
 ["06","Проверка понимания","Помогает убедиться, что ученик понял не только ответ, но и способ его получения.","«Попробуй объяснить, почему здесь нужно действовать именно так, а затем проверь на другом примере»."],
 ["07","Постепенное снятие помощи","Учитель уменьшает объём подсказок по мере роста самостоятельности ученика.","«Первый шаг ты уже сделал сам. Как думаешь, что теперь можно выполнить без моей подсказки?»"],
 ["08","Поддерживающая обратная связь","Отмечает конкретное действие или усилие, а не даёт общую оценку личности ученика.","«Ты верно определил основу. Теперь используем это наблюдение, чтобы проверить остальную часть решения»."]
];
function renderStrategies(){$("strategyGrid").innerHTML=strategies.map(s=>`<article class="strategy-card"><div class="strategy-number">${s[0]} / ПРИЁМ</div><h3>${escapeHtml(s[1])}</h3><p>${escapeHtml(s[2])}</p><div class="phrase-example">${escapeHtml(s[3])}</div></article>`).join("")}
function updateDashboard(){
  const dialogs=appHistory.filter(x=>x.type==="dialogue"),casesDone=appHistory.filter(x=>x.type==="case");
  $("homeSessions").textContent=dialogs.length;$("homeCases").textContent=casesDone.length;
  $("homeAverage").textContent=dialogs.length?Math.round(dialogs.reduce((a,b)=>a+(b.score||0),0)/dialogs.length):"—";
  const total=dialogs.length+casesDone.length;$("homeProgress").style.width=Math.min(100,total/10*100)+"%";
  $("homeProgressText").textContent=total?`Выполнено ${total} учебных активностей. Продолжайте практику.`:"Начните первую тренировку, чтобы увидеть динамику.";
}
function renderResults(){
 const dialogs=appHistory.filter(x=>x.type==="dialogue"),caseDone=appHistory.filter(x=>x.type==="case");
 const avg=dialogs.length?Math.round(dialogs.reduce((a,b)=>a+(b.score||0),0)/dialogs.length):"—";
 $("resultOverview").innerHTML=`<div class="result-stat"><strong>${dialogs.length}</strong><span>завершено диалогов</span></div><div class="result-stat"><strong>${avg}</strong><span>средний балл из 100</span></div><div class="result-stat"><strong>${caseDone.length}/5</strong><span>решено ситуаций</span></div>`;
 if(!appHistory.length){$("historyList").innerHTML='<div class="empty-state">Пока нет завершённых тренировок. Пройдите диалог или решите ситуацию в практикуме.</div>';return}
 $("historyList").innerHTML=appHistory.map(x=>`<div class="history-row"><div><b>${escapeHtml(x.title)}</b><small>${x.type==="dialogue"?"Диалог с учеником":"Практическая ситуация"} · ${new Date(x.date).toLocaleDateString("ru-RU")}</small></div><span class="history-score">${x.type==="dialogue"?x.score+"/100":(x.score?"Верно":"Разбор")}</span></div>`).join("");
}
$("clearHistory").onclick=()=>{if(confirm("Удалить историю тренировок на этом устройстве?")){appHistory=[];saveHistory();renderResults();renderPractice()}};
init();
