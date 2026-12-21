
const $ = id => document.getElementById(id);
let scenarios=[], active=null, history=[], busy=false;
async function api(path, body){
  const r=await fetch(path,{method:body?"POST":"GET",headers:{"Content-Type":"application/json"},body:body?JSON.stringify(body):undefined});
  const data=await r.json(); if(!r.ok) throw new Error(data.detail||"Ошибка сервера"); return data;
}
function show(id){["home","training","report"].forEach(x=>$(x).classList.toggle("hidden",x!==id))}
function bubble(role,text){const el=document.createElement("div");el.className="bubble "+(role==="teacher"?"teacher":"student");el.textContent=text;$("chat").appendChild(el);$("chat").scrollTop=$("chat").scrollHeight}
async function init(){
 try{scenarios=await api("/api/scenarios");$("scenario").innerHTML=scenarios.map(s=>`<option value="${s.id}">${s.subject} · ${s.grade} · ${s.title}</option>`).join("")}
 catch(e){$("scenario").innerHTML='<option>Не удалось загрузить сценарии</option>';alert(e.message)}
}
$("start").onclick=()=>{
 active=scenarios.find(s=>s.id===$("scenario").value);if(!active)return;
 history=[];$("meta").textContent=`${active.subject} · ${active.grade} · ${active.topic}`;$("title").textContent=active.title;$("task").textContent="Учебная задача: "+active.opening;$("chat").innerHTML="";bubble("student",active.opening);show("training");$("reply").focus();
};
$("replyForm").onsubmit=async e=>{
 e.preventDefault();if(busy)return;const text=$("reply").value.trim();if(!text)return;
 busy=true;$("send").disabled=true;$("reply").value="";history.push({role:"teacher",content:text});bubble("teacher",text);
 try{const result=await api("/api/chat",{scenario_id:active.id,history:history.slice(0,-1),teacher_message:text});history.push({role:"student",content:result.student_message});bubble("student",result.student_message)}
 catch(err){history.pop();bubble("student","Не удалось получить ответ: "+err.message)}
 finally{busy=false;$("send").disabled=false;$("reply").focus()}
};
$("finish").onclick=async()=>{
 if(!active||history.length<2){alert("Проведите хотя бы один обмен репликами перед оцениванием.");return}
 $("finish").disabled=true;
 try{const result=await api("/api/evaluate",{scenario_id:active.id,history});renderReport(result);show("report")}
 catch(e){alert(e.message)}
 finally{$("finish").disabled=false}
};
function renderReport(data){
 const root=$("reportBody");root.innerHTML="";
 if(data.scores){const total=document.createElement("h1");total.textContent=`${data.total}/100`;root.appendChild(total);
 data.scores.forEach(s=>{const row=document.createElement("div");row.className="score";const a=document.createElement("span"),b=document.createElement("b");a.textContent=s.criterion+" — "+s.comment;b.textContent=s.score+"/"+s.max;row.append(a,b);root.appendChild(row)})}
 const addList=(title,items)=>{if(!items?.length)return;const box=document.createElement("div");box.className="feedback";const h=document.createElement("b");h.textContent=title;box.appendChild(h);const ul=document.createElement("ul");items.forEach(t=>{const li=document.createElement("li");li.textContent=t;ul.appendChild(li)});box.appendChild(ul);root.appendChild(box)};
 addList("Сильные стороны",data.strengths);addList("Что улучшить",data.improvements);
 if(data.next_step){const p=document.createElement("p");p.textContent="Следующий шаг: "+data.next_step;root.appendChild(p)}
 if(data.raw_feedback){const p=document.createElement("pre");p.textContent=data.raw_feedback;root.appendChild(p)}
}
$("again").onclick=()=>show("home");init();
