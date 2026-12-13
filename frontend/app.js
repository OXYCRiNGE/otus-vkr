import Keycloak from "/keycloak.js";

const kc = new Keycloak({url:"http://localhost:8080",realm:"devknowledge",clientId:"devknowledge-web"});
const $ = id => document.getElementById(id);
const callback = "http://localhost:3000/callback";
const home = "http://localhost:3000/";
let projects = [], ready = false, busy = false, generation = 0;
const bytes = text => new TextEncoder().encode(text.trim()).length;
const status = text => { $("status").textContent = text; };
const errors = {401:"Сессия истекла. Войдите снова.",403:"Доступ к проекту отсутствует или изменился.",422:"Проверьте длину и формат вопроса.",503:"Сервис временно недоступен. Попробуйте позже."};

function clearChat(){
  generation++;
  $("messages").replaceChildren();
  $("question").value = "";
  $("welcome").hidden = false;
  update();
}
function update(){
  const active = ready && projects.some(p => p.project_id === $("project").value);
  $("composer").hidden = !active;
  $("examples").hidden = !active;
  $("clear").disabled = !active || busy;
  $("project").disabled = !ready || !projects.length || busy;
  $("question").disabled = busy;
  $("send").disabled = busy || !active || bytes($("question").value)===0 || bytes($("question").value)>384;
  $("budget").textContent = bytes($("question").value) + " / 384 байт";
  $("budget").style.color = ""; // no inline style needed for validation
}
function resetSession(message){
  ready = false;
  projects = [];
  busy = false;
  kc.clearToken();
  $("project").replaceChildren();
  $("roles").textContent = "";
  $("user").textContent = "";
  $("logout").hidden = true;
  $("login").hidden = false;
  clearChat();
  status(message);
}
async function api(path, init={}){
  try { await kc.updateToken(30); }
  catch { resetSession(errors[401]); throw new Error(errors[401]); }
  if (!kc.token){ resetSession(errors[401]); throw new Error(errors[401]); }
  const res = await fetch(path,{...init,cache:"no-store",headers:{
    "Authorization":"Bearer "+kc.token,
    "Content-Type":"application/json"
  }});
  if (!res.ok){
    if(res.status===401) resetSession(errors[401]);
    const error = new Error(errors[res.status] || "Не удалось выполнить запрос.");
    error.status = res.status;
    throw error;
  }
  return res.json();
}
function chooseProject(){
  clearChat();
  const p = projects.find(p => p.project_id === $("project").value);
  $("roles").textContent = p ? "Роли: "+p.roles.join(", ") : "";
  status(p ? "Готов к работе · "+p.name : "Нет доступных проектов");
  update();
}
function addMessage(kind,text,sources=[]){
  const box = document.createElement("article");
  box.className = "message "+kind;
  const label = document.createElement("div");
  label.className = "message-label";
  label.textContent = kind==="user" ? "ВЫ" : "DEVKNOWLEDGE AI";
  const body = document.createElement("div");
  body.className = "message-text";
  body.textContent = text;
  box.append(label,body);
  if(sources.length){
    const section=document.createElement("div");
    section.className="sources";
    const title=document.createElement("strong");
    title.textContent="Источники";
    section.append(title);
    for(const source of sources){
      const card=document.createElement("div");
      card.className="source";
      const name=document.createElement("strong");
      name.textContent=source.filename;
      const details=document.createElement("small");
      details.textContent="Версия "+source.version+(source.page ? " · Страница "+source.page : "")+" · "+source.locator;
      card.append(name,details);
      section.append(card);
    }
    box.append(section);
  }
  $("welcome").hidden=true;
  $("messages").append(box);
  $("messages").scrollTop=$("messages").scrollHeight;
  return box;
}
$("login").addEventListener("click",()=>kc.login({redirectUri:callback}).catch(()=>status("Не удалось начать вход.")));
$("logout").addEventListener("click",async()=>{
  // Build logout URL before clearing the in-memory ID token.
  const url=kc.createLogoutUrl({redirectUri:home});
  resetSession("Выход из системы…");
  window.location.assign(url);
});
$("clear").addEventListener("click",clearChat);
$("project").addEventListener("change",chooseProject);
$("question").addEventListener("input",update);
$("examples").addEventListener("click",event=>{
  const button=event.target.closest("button[data-question]");
  if(button && !busy){$("question").value=button.dataset.question;update();$("question").focus();}
});
$("composer").addEventListener("submit",async event=>{
  event.preventDefault();
  const question=$("question").value.trim();
  const project_id=$("project").value;
  if(!ready || busy || !projects.some(p=>p.project_id===project_id) || !question || bytes(question)>384)return;
  const current=generation;
  busy=true;
  addMessage("user",question);
  $("question").value="";
  const pending=addMessage("assistant","Ищу и проверяю информацию…");
  status("Поиск и верификация ответа…");
  update();
  try{
    const result=await api("/api/v1/query",{method:"POST",body:JSON.stringify({project_id,question})});
    if(current!==generation || !ready)return;
    pending.remove();
    addMessage("assistant",result.answer,result.sources);
    status(result.status==="answered"?"Ответ получен":"Недостаточно подтверждённых данных");
  }catch(error){
    if(current!==generation || !ready)return;
    pending.remove();
    if(error.status===403){
      clearChat();
      ready=false;
      status(errors[403]+" Обновите страницу.");
    }else{
      addMessage("assistant error",error.status ? error.message : "Не удалось связаться с сервисом.");
      status("Запрос не выполнен");
    }
  }finally{
    if(current===generation){busy=false;update();}
    else if(!ready){busy=false;update();}
  }
});
async function start(){
  try{
    const authenticated=await kc.init({onLoad:"check-sso",pkceMethod:"S256",
      redirectUri:callback,checkLoginIframe:false});
    if(!authenticated){$("login").hidden=false;status("Войдите в систему");return;}
    if(location.pathname==="/callback")history.replaceState(null,"","/");
    const identity=await api("/api/v1/me");
    projects=await api("/api/v1/projects");
    $("user").textContent=identity.username || "Пользователь";
    $("logout").hidden=false;
    $("project").replaceChildren(...projects.map(p=>new Option(p.name,p.project_id)));
    ready=true;
    chooseProject();
  }catch(error){
    resetSession("Не удалось подключиться к системе. Повторите вход.");
  }
}
update();
start();
