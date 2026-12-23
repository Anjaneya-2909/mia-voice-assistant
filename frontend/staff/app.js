"use strict";
const $ = id => document.getElementById(id);
const adminKey = $("adminKey");
let key = "", generation = 0, scheduleSeq = 0, residentSeq = 0;
let store = {activities:[], meals:[]}, residents = [];
let selected = berlinToday();
const dateInput = $("scheduleDate");
dateInput.value = selected;
function berlinToday() {
  const values = Object.fromEntries(new Intl.DateTimeFormat("en-CA",{timeZone:"Europe/Berlin",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date()).map(x=>[x.type,x.value]));
  return `${values.year}-${values.month}-${values.day}`;
}
// Date-only arithmetic deliberately uses UTC; no browser timezone or DST shift.
const parseDate = value => new Date(value+"T12:00:00Z");
const iso = d => d.toISOString().slice(0,10);
function shift(value,n){const d=parseDate(value);d.setUTCDate(d.getUTCDate()+n);return iso(d);}
function monday(value){return shift(value,-((parseDate(value).getUTCDay()+6)%7));}
function displayDate(value,opts={day:"2-digit",month:"2-digit",year:"numeric"}){return parseDate(value).toLocaleDateString("de-DE",{...opts,timeZone:"UTC"});}
function el(tag, text="", cls=""){const node=document.createElement(tag);node.textContent=text;if(cls)node.className=cls;return node;}
function action(label,fn,cls="secondary"){const b=el("button",label,cls);b.type="button";b.onclick=fn;return b;}
function statusTag(status){return el("span", status==="published"?"Veröffentlicht":status==="draft"?"Entwurf":status,"tag "+(status==="published"?"published":"draft"));}
function translateError(detail){
  if(Array.isArray(detail))return detail.map(x=>{
    const msg=x.msg||"Ungültige Eingabe";
    if(msg.includes("Reminder requires a start time"))return "Bitte geben Sie eine Startzeit für die Erinnerung ein.";
    if(msg.includes("Recurrence end is required"))return "Bitte ein Enddatum für die Wiederholung auswählen.";
    if(msg.includes("Recurrence end must"))return "Das Enddatum muss zwischen dem Startdatum und maximal 365 Tagen danach liegen.";
    if(msg.includes("Recurrence end is only allowed"))return "Ein Enddatum ist nur bei wiederkehrenden Aktivitäten erforderlich.";
    if(msg.includes("Age or date of birth"))return "Bitte Alter oder Geburtsdatum angeben.";
    if(msg.includes("future"))return "Geburtsdatum darf nicht in der Zukunft liegen.";
    if(msg.includes("authorization"))return "Bitte bestätigen Sie die Autorisierung des Notfallkontakts.";
    if(msg.includes("End time"))return "Die Endzeit muss nach der Startzeit liegen.";
    if(msg.includes("Date must")||msg.includes("date"))return "Bitte geben Sie ein gültiges Datum ein.";
    return "Bitte überprüfen Sie das Feld: "+({full_name:"Name",title:"Titel",option_description:"Speise",age:"Alter",voice_rate:"Sprechtempo",voice_volume:"Lautstärke"}[x.loc?.at(-1)]||x.loc?.at(-1)||"Eingabe")+".";
  }).join(" ");
  return typeof detail==="string"?detail:"Die Anfrage ist fehlgeschlagen.";
}
async function request(path, method="GET", body, credential=key){
  const res=await fetch(path,{method,headers:{"Content-Type":"application/json","X-Admin-Key":credential},body:body===undefined?undefined:JSON.stringify(body),cache:"no-store"});
  const data=await res.json().catch(()=>({}));
  if(!res.ok)throw new Error(translateError(data.detail));
  return data;
}
async function busy(button,fn){if(button.disabled)return; const old=button.textContent;button.disabled=true;button.textContent="Bitte warten …";button.setAttribute("aria-busy","true");try{return await fn();}finally{button.disabled=false;button.textContent=old;button.removeAttribute("aria-busy");}}
function feedback(title,message){
  $("feedbackTitle").textContent=title;$("feedbackText").textContent=message;
  $("feedbackExtra").replaceChildren();$("feedbackActions").replaceChildren();
  if(!$("feedbackDialog").open)$("feedbackDialog").showModal();
}
function feedbackAction(label,fn,cls=""){
  const button=action(label,()=>busy(button,async()=>{try{await fn();}catch(e){$("feedbackText").textContent=e.message;}}),cls);$("feedbackActions").append(button);
}
$("closeFeedback").onclick=()=>$("feedbackDialog").close();
$("feedbackDialog").addEventListener("close",()=>{if(!$("feedbackDialog").open){$("feedbackExtra").replaceChildren();$("feedbackActions").replaceChildren();$("feedbackText").textContent="";}});
function view(name){$("scheduleView").hidden=name!=="schedule";$("residentsView").hidden=name!=="residents";$("historyView").hidden=name!=="history";$("pageTitle").textContent=({schedule:"Wochenplan",residents:"Bewohner",history:"Teilnahmeverlauf"})[name];if(name==="history"&&key)loadHistory(0);document.querySelectorAll("[data-view]").forEach(b=>b.dataset.view===name?b.setAttribute("aria-current","page"):b.removeAttribute("aria-current"));}
document.querySelectorAll("[data-view]").forEach(b=>b.onclick=()=>view(b.dataset.view));
$("loginForm").onsubmit=async e=>{
  e.preventDefault();const button=e.currentTarget.querySelector("button");
  await busy(button,async()=>{try{
    const candidate=adminKey.value.trim();if(!candidate)throw new Error("Bitte geben Sie einen Schlüssel ein.");
    // The schedule endpoint explicitly requires configured credentials.
    await request("/v1/admin/schedule?start_date="+selected+"&end_date="+selected,"GET",undefined,candidate);
    key=candidate;generation++;adminKey.value="";$("loginMessage").textContent="";
    $("loginPanel").hidden=true;$("workspace").hidden=false;$("disconnect").hidden=false;
    $("connectionStatus").className="connected";$("connectionStatus").textContent="Verbunden";
    await Promise.all([loadSchedule(),loadResidents()]);if(!$("historyView").hidden)await loadHistory(0);
  }catch(err){$("loginMessage").textContent=err.message;}});
};
$("disconnect").onclick=()=>{
  generation++;key="";store={activities:[],meals:[]};residents=[];
  document.querySelectorAll("dialog[open]").forEach(d=>d.close());document.querySelectorAll("dialog form").forEach(f=>f.reset());$("activityResidentId").replaceChildren();$("residentList").replaceChildren();$("scheduleList").replaceChildren();$("weekDays").replaceChildren();
  $("historyList").replaceChildren();$("historyResident").replaceChildren(new Option("Alle Bewohner",""));$("historyMessage").textContent="";$("participationResident").replaceChildren();participationData=null;participationId=null;view("schedule");
  $("workspace").hidden=true;$("disconnect").hidden=true;$("loginPanel").hidden=false;$("connectionStatus").className="";$("connectionStatus").textContent="Nicht verbunden";adminKey.focus();
};
function setDate(value){if(!value)return;selected=value;dateInput.value=value;loadSchedule();}
dateInput.onchange=()=>{if(!dateInput.value){dateInput.value=selected;return;}setDate(dateInput.value);};
$("previousWeek").onclick=()=>setDate(shift(selected,-7));$("nextWeek").onclick=()=>setDate(shift(selected,7));$("todayButton").onclick=()=>setDate(berlinToday());$("refreshSchedule").onclick=()=>loadSchedule();
function allEntries(){return [...store.activities.map(r=>({...r,kind:"activity"})),...store.meals.map(r=>({...r,kind:"meal"}))];}
async function loadSchedule(){
  if(!key)return;
  const seq=++scheduleSeq, g=generation,start=monday(selected),end=shift(start,6);
  $("weekLabel").textContent=displayDate(start)+" – "+displayDate(end);
  $("scheduleMessage").textContent="Wochenplan wird geladen …";
  store={activities:[],meals:[]};renderSchedule();
  try{
    const data=await request("/v1/admin/schedule?"+new URLSearchParams({start_date:start,end_date:end}));
    if(seq!==scheduleSeq||g!==generation)return;
    store=data;renderSchedule();$("scheduleMessage").textContent="Wählen Sie einen Tag aus, um die Einträge anzuzeigen.";
  }catch(e){if(seq===scheduleSeq&&g===generation){$("scheduleMessage").textContent=e.message;renderSchedule();}}
}
function renderSchedule(){
  const entries=allEntries();$("activityCount").textContent=store.activities.length;$("mealCount").textContent=store.meals.length;$("draftCount").textContent=entries.filter(r=>r.status==="draft").length;
  const days=$("weekDays");days.replaceChildren();const start=monday(selected);
  for(let i=0;i<7;i++){
    const date=shift(start,i), rows=entries.filter(r=>r.date===date);
    const button=action("",()=>{selected=date;dateInput.value=date;$("showWeek").checked=false;renderSchedule();},"day");
    button.setAttribute("aria-pressed",String(date===selected));button.setAttribute("aria-label",displayDate(date,{weekday:"long",day:"numeric",month:"long",year:"numeric"})+", "+rows.length+" Einträge");
    if(date===berlinToday()){button.classList.add("today");button.setAttribute("aria-current","date");}
    button.append(el("span",displayDate(date,{weekday:"short"})),el("strong",displayDate(date,{day:"2-digit"})),el("small",rows.length===1?"1 Eintrag":rows.length+" Einträge"));
    if(rows.some(r=>r.status==="draft")){const note=el("small","Entwurf");note.prepend(el("span","","dot"));button.append(note);}
    days.append(button);
  }
  renderEntries();
}
const priorityRank=p=>({high:0,normal:1,low:2}[p]??1);
const seriesLabels={daily:"Täglich",weekly:"Wöchentlich",monthly:"Monatlich"};
function renderEntries(){
  const whole=$("showWeek").checked,status=$("statusFilter").value,type=$("typeFilter").value,priority=$("priorityFilter").value,search=$("contentSearch").value.trim().toLocaleLowerCase("de");
  $("dayLabel").textContent=whole?"Alle Einträge dieser Woche":displayDate(selected,{weekday:"long",day:"numeric",month:"long",year:"numeric"});
  const list=$("scheduleList");list.replaceChildren();
  const rows=allEntries().filter(r=>(whole||r.date===selected)&&(!status||r.status===status)&&(!type||r.kind===type)&&(!priority||(r.kind==="activity"&&(r.priority||"normal")===priority))&&(!search||[r.title,r.option_description,r.meal_type,r.resident_name,r.location,r.description,r.id].join(" ").toLocaleLowerCase("de").includes(search))).sort((a,b)=>a.date.localeCompare(b.date)||a.kind.localeCompare(b.kind)||(a.kind==="meal"?(["Frühstück","Mittagessen","Abendessen"].indexOf(a.meal_type)-["Frühstück","Mittagessen","Abendessen"].indexOf(b.meal_type)):((a.start_time||"99:99").localeCompare(b.start_time||"99:99")||priorityRank(a.priority)-priorityRank(b.priority)))||a.id-b.id);
  $("contentStatus").textContent=rows.length===1?"1 Eintrag":rows.length+" Einträge";
  if(!rows.length){list.append(el("div","Keine Einträge für diese Auswahl.","empty"));return;}
  let previous="";
  for(const r of rows){
    if(whole&&previous!==r.date){list.append(el("h3",displayDate(r.date,{weekday:"long",day:"numeric",month:"long"}),"group-title"));previous=r.date;}
    const meal=r.kind==="meal",title=meal?r.option_description:r.title;
    const card=el("article","","entry "+(meal?"meal":"activity")+(r.priority==="high"?" high-priority":""));
    const time=el("div",meal?r.meal_type:(r.start_time?(r.start_time+(r.end_time?"–"+r.end_time:"")+" Uhr"):"Ohne Uhrzeit"),"time");
    const info=el("div");info.append(el("h3",title),el("p",[meal?"Alle Bewohner":r.resident_id===null?"Alle Bewohner":r.resident_name||"Bewohner "+r.resident_id,r.location,r.description,"ID "+r.id].filter(Boolean).join(" · ")),statusTag(r.status));
    if(!meal&&r.priority==="high")info.append(el("span","Hohe Priorität","tag priority-high"));
    if(!meal&&r.priority==="low")info.append(el("span","Niedrige Priorität","tag priority-low"));
    if(!meal&&r.reminder_minutes!=null)info.append(el("span",r.reminder_minutes===0?"Erinnerung zum Beginn":"Erinnerung "+r.reminder_minutes+" Min. vorher","tag reminder-tag"));
    if(r.series_id)info.append(el("span","↻ "+(seriesLabels[r.series_frequency]||"Serie"),"tag series-tag"));
    if(!meal&&r.status==="published"){
      if(r.participation_status)info.append(participationTag(r.participation_status));
      else if(r.participation_count)info.append(el("span",r.participation_count+" Teilnahmestatus erfasst","tag participation-tag"));
    }
    const actions=el("div","","actions");
    if(!meal&&r.status==="published")actions.append(action("Teilnahme",()=>openParticipation(r.id)));
    if(r.series_id)actions.append(action("Serie",()=>seriesOptions(r)));
    if(r.status==="draft")actions.append(action("Veröffentlichen",()=>confirmPublish(r),""));
    actions.append(action("Bearbeiten",()=>openEntry(r.kind,r)),action("Löschen",()=>confirmDelete(r),"danger"));
    card.append(time,info,actions);list.append(card);
  }
}
$("priorityFilter").onchange=renderEntries;$("showWeek").onchange=renderEntries;$("statusFilter").onchange=renderEntries;$("typeFilter").onchange=renderEntries;$("contentSearch").oninput=renderEntries;
function confirmPublish(r){feedback("Eintrag veröffentlichen?", "Dieser Eintrag wird für die zugeordneten Bewohner sichtbar.");feedbackAction("Jetzt veröffentlichen",()=>publish(r.kind,r.id));}
async function publish(kind,id){await request("/v1/admin/publish","POST",{kind,id});feedback("Veröffentlicht","Eintrag "+id+" ist jetzt für die zugeordneten Bewohner verfügbar.");await loadSchedule();}
function confirmDelete(r){feedback("Eintrag endgültig löschen?", (r.title||r.option_description)+" · ID "+r.id+". "+(r.series_id?"Nur dieser Einzeltermin wird gelöscht. ":"")+"Diese Aktion kann nicht rückgängig gemacht werden.");feedbackAction("Endgültig löschen",async()=>{await request("/v1/admin/"+(r.kind==="activity"?"activities":"menus")+"/"+r.id,"DELETE");feedback("Eintrag gelöscht","Der Eintrag wurde aus dem Plan entfernt.");await loadSchedule();},"danger");}
const fields={activity:["resident_id","title","date","start_time","end_time","location","description","priority","reminder_minutes"],meal:["date","meal_type","option_description"]};
async function publishSeries(id){
  const result=await request("/v1/admin/activity-series/"+encodeURIComponent(id)+"/publish","POST");
  feedback("Serie veröffentlicht",result.published_count+" Entwürfe wurden veröffentlicht.");
  await loadSchedule();
}
function seriesOptions(r){
  const from=r.date>berlinToday()?r.date:berlinToday();
  const originalEnd=r.series_until?displayDate(r.series_until):"–";
  feedback("Serienoptionen",r.title+" · "+(seriesLabels[r.series_frequency]||"Serie")+" · ursprünglich bis "+originalEnd+". Einzeltermine lassen sich separat bearbeiten.");
  feedbackAction("Alle Entwürfe veröffentlichen",()=>{
    feedback("Ganze Serie veröffentlichen?","Alle noch unveröffentlichten Termine dieser Serie werden für die zugeordneten Bewohner sichtbar.");
    feedbackAction("Serie veröffentlichen",()=>publishSeries(r.series_id));
  });
  feedbackAction("Serie ab "+displayDate(from)+" beenden",()=>{
    feedback("Serie beenden?","Alle Termine dieser Serie ab "+displayDate(from)+" werden gelöscht. Frühere Termine bleiben erhalten.");
    feedbackAction("Ab diesem Datum löschen",async()=>{
      const result=await request("/v1/admin/activity-series/"+encodeURIComponent(r.series_id)+"?from_date="+encodeURIComponent(from),"DELETE");
      feedback("Serie beendet",result.deleted_count+" Termine wurden entfernt.");await loadSchedule();
    },"danger");
  },"secondary");
}
const recurrenceChoice=$("recurrenceChoice"),recurrenceEnd=$("recurrenceEnd");
function updateRecurrence(){
  const form=$("activityForm"), editing=Boolean(form.dataset.editId);
  recurrenceChoice.disabled=editing;$("recurrenceField").hidden=editing;
  const repeating=!editing&&recurrenceChoice.value!=="none";
  $("recurrenceEndField").hidden=!repeating;recurrenceEnd.disabled=!repeating;recurrenceEnd.required=repeating;
  const preview=$("recurrencePreview");preview.hidden=!repeating;preview.classList.remove("invalid");
  recurrenceEnd.setCustomValidity("");
  if(!repeating)return;
  const start=form.elements.date.value,end=recurrenceEnd.value;
  if(start){recurrenceEnd.min=start;recurrenceEnd.max=shift(start,365);}
  if(!start||!end){preview.textContent="Wählen Sie ein Start- und Enddatum. Die Termine werden als Entwürfe gespeichert.";return;}
  if(end<start||end>shift(start,365)){
    const msg="Das Enddatum muss zwischen dem Startdatum und maximal 365 Tagen danach liegen.";
    preview.textContent=msg;preview.classList.add("invalid");recurrenceEnd.setCustomValidity(msg);return;
  }
  let count=0,last=start;
  for(let d=start,i=0;d<=end;d=shift(d,1),i++){
    if(recurrenceChoice.value==="daily"||(recurrenceChoice.value==="weekly"&&i%7===0)||(recurrenceChoice.value==="monthly"&&parseDate(d).getUTCDate()===parseDate(start).getUTCDate())){count++;last=d;}
  }
  preview.textContent=count+" "+(count===1?"Termin":"Termine")+" · "+displayDate(start)+" bis "+displayDate(last)+". "+(recurrenceChoice.value==="monthly"?"Monate ohne diesen Kalendertag werden übersprungen. ":"")+"Alle Termine werden zunächst als Entwürfe gespeichert.";
}
function updateReminder(){
  const form=$("activityForm"),choice=$("reminderMinutes");
  const needsTime=choice.value!==""&&!form.elements.start_time.value;
  form.elements.start_time.required=choice.value!=="";
  $("reminderHint").textContent=needsTime?"Bitte eine Startzeit eingeben.":choice.value===""?"Optional.":"MIA erinnert nach der Veröffentlichung.";
}
$("reminderMinutes").onchange=updateReminder;$("activityForm").elements.start_time.onchange=updateReminder;
recurrenceChoice.onchange=updateRecurrence;recurrenceEnd.onchange=updateRecurrence;$("activityForm").elements.date.onchange=updateRecurrence;
function populateResidents(selectedId=""){
  const select=$("activityResidentId");select.replaceChildren(new Option("Bewohner auswählen",""),new Option("Alle Bewohner","shared"));
  for(const r of residents.filter(r=>r.is_active))select.add(new Option(r.full_name+" · Zimmer "+(r.room_number||"–"),String(r.id)));
  select.value=selectedId;
}
function openEntry(kind,entry=null){
  const form=$(kind+"Form"),d=$(kind+"Dialog");form.reset();delete form.dataset.editId;$(kind+"Error").textContent="";
  if(kind==="activity")populateResidents();
  form.elements.date.value=selected;
  if(entry){form.dataset.editId=String(entry.id);for(const field of fields[kind]){
    if(field==="resident_id"&&entry.resident_id===null)form.elements[field].value="shared";
    else form.elements[field].value=entry[field]??(field==="priority"?"normal":"");
  }}
  $(kind+"Heading").textContent=(kind==="activity"?"Aktivität":"Mahlzeit")+(entry?" bearbeiten":" erstellen");
  $(kind+"Hint").textContent=entry?.status==="published"?"Achtung: Nach dem Speichern ist der Eintrag wieder ein Entwurf, bis Sie ihn erneut veröffentlichen.":"Entwürfe sind für Bewohner erst nach der Veröffentlichung sichtbar.";
  if(kind==="activity"){
    if(entry?.status==="published")$("activityHint").textContent+=" Die neue Version beginnt mit dem Teilnahmestatus Geplant. Der bisherige Verlauf bleibt erhalten.";
    if(entry?.series_id)$("activityHint").textContent+=" Nur dieser Termin der Serie wird geändert.";
    updateRecurrence();updateReminder();
  }
  form.querySelector("button[type=submit]").textContent=entry?"Änderungen als Entwurf speichern":"Als Entwurf speichern";d.showModal();
}
$("newActivity").onclick=()=>openEntry("activity");$("newMeal").onclick=()=>openEntry("meal");
for(const kind of ["activity","meal"]){
  const form=$(kind+"Form"),d=$(kind+"Dialog"),button=form.querySelector("button[type=submit]");
  form.querySelector(".cancel-schedule-edit").onclick=()=>d.close();
  form.onsubmit=async e=>{e.preventDefault();$(kind+"Error").textContent="";await busy(button,async()=>{try{
    const values=Object.fromEntries(new FormData(form));if(kind==="activity"){if(!values.recurrence||values.recurrence==="none"){delete values.recurrence;delete values.recurrence_until;}values.reminder_minutes=values.reminder_minutes===""?null:Number(values.reminder_minutes);values.resident_id=values.resident_id==="shared"?null:Number(values.resident_id);if(values.start_time&&values.end_time&&values.end_time<=values.start_time)throw new Error("Die Endzeit muss nach der Startzeit liegen.");}
    const endpoint="/v1/admin/"+(kind==="activity"?"activities":"menus");const id=form.dataset.editId;
    const result=await request(endpoint+(id?"/"+id:""),id?"PUT":"POST",values);
    d.close();selected=values.date;dateInput.value=selected;$("showWeek").checked=false;
    $("typeFilter").value="";$("statusFilter").value="";$("priorityFilter").value="";$("contentSearch").value="";
    if(result.series_id){
      feedback("Serie gespeichert",result.created_count+" Termine als Entwurf gespeichert. "+displayDate(result.first_date)+" bis "+displayDate(result.last_date)+". Noch nicht veröffentlicht.");
      feedbackAction("Alle Termine veröffentlichen",()=>publishSeries(result.series_id));
    }else{
      feedback("Entwurf gespeichert",(values.title||values.option_description)+" · ID "+result.id+". Noch nicht veröffentlicht.");
      feedbackAction("Jetzt veröffentlichen",()=>publish(kind,result.id));
    }
    await loadSchedule();
  }catch(e){$(kind+"Error").textContent=e.message;}});};
}
async function loadResidents(){
  const seq=++residentSeq,g=generation;if(!key)return;
  $("residentMessage").textContent="Bewohner werden geladen …";
  try{
    const data=await request("/v1/admin/residents?include_inactive=true");
    if(seq!==residentSeq||g!==generation)return;residents=data.residents;renderResidents();populateHistoryResidents();
  }catch(e){if(seq===residentSeq&&g===generation){residents=[];renderResidents();$("residentMessage").textContent=e.message;}}
}
function renderResidents(){
  const q=$("residentSearch").value.trim().toLocaleLowerCase("de");
  const list=$("residentList");list.replaceChildren();
  const rows=residents.filter(r=>[r.full_name,r.preferred_name,r.id,r.room_number].join(" ").toLocaleLowerCase("de").includes(q));
  $("residentMessage").textContent=rows.length+" Bewohner · "+rows.filter(r=>r.is_active).length+" aktiv";
  if(!rows.length){list.append(el("li","Keine Bewohner gefunden.","empty"));return;}
  for(const r of rows){
    const row=el("li"),info=el("div"),actions=el("div","","actions");
    info.append(el("strong",r.full_name),el("p","ID "+r.id+" · Zimmer "+(r.room_number||"–")),el("span",r.is_active?"Aktiv":"Inaktiv","tag "+(r.is_active?"published":"draft")));
    actions.append(action("Bearbeiten",async()=>{try{await openResident(r.id);}catch(e){feedback("Profil nicht verfügbar",e.message);}}));
    if(r.is_active){
      const assign=action("Gerät zuweisen",()=>busy(assign,async()=>{try{await assignDevice(r);}catch(e){feedback("Gerät nicht zugewiesen",e.message);}}),"");
      actions.append(assign,action("Deaktivieren",()=>{feedback("Bewohner deaktivieren?",r.full_name+" · Zugeordnete Geräte werden ebenfalls deaktiviert.");feedbackAction("Deaktivieren",async()=>{await request("/v1/admin/residents/"+r.id+"/deactivate","POST");feedback("Bewohner deaktiviert","Profil und Geräte wurden deaktiviert.");await loadResidents();},"danger");},"danger"));
    }
    row.append(info,actions);list.append(row);
  }
}
$("residentSearch").oninput=renderResidents;$("searchResidentsButton").onclick=loadResidents;
const residentForm=$("residentForm"),residentDialog=$("residentDialog");
async function openResident(id){
  residentForm.elements.preferred_language.querySelectorAll("[data-legacy-language]").forEach(o=>o.remove());residentForm.reset();$("residentId").value="";$("residentFormError").textContent="";
  $("residentFormHeading").textContent=id?"Bewohner bearbeiten":"Bewohner hinzufügen";$("saveResidentButton").textContent=id?"Änderungen speichern":"Bewohner speichern";
  if(id){const r=await request("/v1/admin/residents/"+id);$("residentId").value=id;for(const [field,value] of Object.entries(r)){const input=residentForm.elements.namedItem(field);if(!input)continue;if(input.type==="checkbox")input.checked=Boolean(value);else {
    if(field==="preferred_language"&&value&&![...input.options].some(o=>o.value===value)){
      const opt=new Option(value+" (gespeicherter Sprachwunsch)",value);opt.dataset.legacyLanguage="true";input.add(opt);
    }
    input.value=value??"";
  }}}
  residentForm.elements.date_of_birth.max=berlinToday();residentDialog.showModal();
}
$("newResident").onclick=()=>openResident();$("cancelResidentEditButton").onclick=()=>residentDialog.close();
residentForm.onsubmit=async e=>{e.preventDefault();const v=Object.fromEntries(new FormData(residentForm)),id=$("residentId").value;await busy($("saveResidentButton"),async()=>{try{
  if(!v.age&&!v.date_of_birth)throw new Error("Bitte Alter oder Geburtsdatum angeben.");
  if(v.emergency_contact.trim()&&!v.emergency_contact_authorized)throw new Error("Bitte bestätigen Sie die Autorisierung des Notfallkontakts.");
  const data={full_name:v.full_name,age:v.age?Number(v.age):null,date_of_birth:v.date_of_birth||null,room_number:v.room_number||null,preferred_name:v.preferred_name||null,preferred_language:v.preferred_language,voice_rate:Number(v.voice_rate),voice_volume:Number(v.voice_volume),general_notes:v.general_notes||null,emergency_contact:v.emergency_contact||null,emergency_contact_authorized:v.emergency_contact_authorized==="on"};
  const r=await request("/v1/admin/residents"+(id?"/"+id:""),id?"PUT":"POST",data);
  residentDialog.close();feedback(id?"Änderungen gespeichert":"Bewohner hinzugefügt",r.full_name+" · Bewohner-ID "+r.id);await loadResidents();
}catch(e){$("residentFormError").textContent=e.message;}});};
async function assignDevice(r){
  const result=await request("/v1/admin/residents/"+r.id+"/devices","POST",{label:"MIA-Gerät für Bewohner "+r.id});
  feedback("Gerät zugewiesen",r.full_name+" · Geräte-ID "+result.device_id);
  const label=el("label","Einmaliger Gerätezugangscode");const code=el("input");code.value=result.device_token;code.readOnly=true;label.append(code);
  $("feedbackExtra").append(label,el("p","Kopieren Sie den Code und geben Sie ihn in der Bewohneransicht unter Geräteeinrichtung ein. Er wird nur einmal angezeigt."));
  feedbackAction("Code kopieren",async()=>{try{await navigator.clipboard.writeText(code.value);$("feedbackText").textContent="Code kopiert.";}catch{code.select();$("feedbackText").textContent="Bitte kopieren Sie den markierten Code manuell.";}}); 
}

// Participation is staff-managed, not inferred from responses or reminder acknowledgement.
const participationLabels={scheduled:"Geplant",in_progress:"Läuft",completed:"Abgeschlossen",cancelled:"Teilnahme abgesagt",not_attended:"Nicht teilgenommen"};
function participationTag(status){return el("span",participationLabels[status]||status,"tag participation-tag participation-"+status);}
for(const [value,label] of Object.entries(participationLabels)){
  $("participationStatus").add(new Option(label,value));
  $("historyStatus").add(new Option(label,value));
}
let participationId=null,participationData=null,participationSeq=0,participationSaving=false;
const participationDialog=$("participationDialog");
function displayChangedTime(value){return value?new Date(value.replace(" ","T")+"Z").toLocaleString("de-DE",{timeZone:"Europe/Berlin",dateStyle:"short",timeStyle:"short"}):"–";}
function currentResidentParticipation(){
  return participationData?.residents.find(r=>String(r.resident_id)===$("participationResident").value);
}
function showParticipationStatus(){
  const row=currentResidentParticipation();
  if(!row)return;
  $("participationStatus").value=row.status;
  for(const opt of $("participationStatus").options){
    opt.disabled=!participationData.has_started&&!["scheduled","cancelled",row.status].includes(opt.value);
  }
  $("participationCurrent").textContent="Aktuell: "+participationLabels[row.status]+(row.updated_time?" · zuletzt gespeichert "+displayChangedTime(row.updated_time):"")+
    (!participationData.has_started?" · Teilnahme kann ab Beginn erfasst werden.":"");
  $("saveParticipation").disabled=false;
}
async function openParticipation(id,preferred=""){
  const seq=++participationSeq,g=generation;
  participationId=id;participationData=null;$("participationDetails").textContent="";
  $("participationMessage").textContent="Teilnahme wird geladen …";$("participationMessage").className="muted";$("participationForm").hidden=true;
  $("participationResident").replaceChildren();
  if(!participationDialog.open)participationDialog.showModal();
  try{
    const data=await request("/v1/admin/activities/"+id+"/participation");
    if(seq!==participationSeq||g!==generation||!participationDialog.open)return;
    participationData=data;
    const a=data.activity;$("participationDetails").textContent=a.title+" · "+displayDate(a.date)+(a.start_time?" · "+a.start_time+" Uhr":"")+(a.location?" · "+a.location:"");
    if(!data.residents.length){$("participationMessage").textContent="Keine aktiven zugeordneten Bewohner verfügbar.";return;}
    for(const r of data.residents)$("participationResident").add(new Option(r.full_name+" · Zimmer "+(r.room_number||"–"),String(r.resident_id)));
    if(preferred&&data.residents.some(r=>String(r.resident_id)===preferred))$("participationResident").value=preferred;
    $("participationForm").hidden=false;$("participationMessage").textContent="";showParticipationStatus();
  }catch(e){if(seq===participationSeq&&g===generation){$("participationMessage").textContent=e.message;$("participationMessage").className="error";}}
}
$("participationResident").onchange=()=>{$("participationMessage").textContent="";showParticipationStatus();};
$("reloadParticipation").onclick=()=>openParticipation(participationId,$("participationResident").value);
$("closeParticipation").onclick=()=>participationDialog.close();
participationDialog.addEventListener("cancel",e=>{if(participationSaving)e.preventDefault();});
participationDialog.addEventListener("close",()=>{participationSeq++;participationData=null;$("participationResident").replaceChildren();$("participationDetails").textContent="";$("participationMessage").textContent="";});
$("participationForm").onsubmit=async e=>{
  e.preventDefault();const row=currentResidentParticipation();if(!row||participationSaving)return;
  const seq=participationSeq,g=generation,status=$("participationStatus").value;
  const msg=$("participationMessage");msg.className="muted";msg.textContent="";
  participationSaving=true;
  for(const id of ["participationResident","participationStatus","reloadParticipation","closeParticipation"])$(id).disabled=true;
  await busy($("saveParticipation"),async()=>{try{
    const data=await request("/v1/admin/activities/"+participationId+"/participation/"+row.resident_id,"PUT",
      {status,activity_version:participationData.activity.version,expected_revision:row.revision});
    if(seq!==participationSeq||g!==generation)return;
    Object.assign(row,data);showParticipationStatus();msg.className="success-message";
    msg.textContent="Gespeichert: "+row.full_name+" · "+participationLabels[data.status]+".";
    await loadSchedule();
  }catch(err){if(seq===participationSeq&&g===generation){msg.className="error";msg.textContent=err.message;}}});
  participationSaving=false;
  for(const id of ["participationResident","participationStatus","reloadParticipation","closeParticipation"])$(id).disabled=false;
};
$("historyStart").value=shift(berlinToday(),-6);$("historyEnd").value=berlinToday();
let historySeq=0,historyOffset=0,historyLimit=25;
function populateHistoryResidents(){
  const select=$("historyResident"),previous=select.value;
  select.replaceChildren(new Option("Alle Bewohner",""));
  for(const r of residents)select.add(new Option(r.full_name+(r.is_active?"":" (inaktiv)"),String(r.id)));
  if([...select.options].some(o=>o.value===previous))select.value=previous;
}
async function loadHistory(offset=0){
  if(!key)return;
  const seq=++historySeq,g=generation,params=new URLSearchParams({start_date:$("historyStart").value,end_date:$("historyEnd").value,limit:historyLimit,offset});
  if($("historyResident").value)params.set("resident_id",$("historyResident").value);
  if($("historyStatus").value)params.set("status",$("historyStatus").value);
  const msg=$("historyMessage"),list=$("historyList");list.replaceChildren();msg.className="muted";msg.textContent="Verlauf wird geladen …";
  $("historyPrevious").disabled=true;$("historyNext").disabled=true;
  try{
    const data=await request("/v1/admin/participation-history?"+params);
    if(seq!==historySeq||g!==generation)return;
    historyOffset=data.offset;msg.textContent=data.total? (data.offset+1)+"–"+(data.offset+data.history.length)+" von "+data.total+" Änderungen":"Keine Änderungen in diesem Zeitraum.";
    if(!data.history.length)list.append(el("div","Keine erfasste Teilnahme für diese Auswahl.","empty"));
    for(const row of data.history){
      const card=el("article","","history-entry"),heading=el("div"),change=el("div","","history-transition");
      heading.append(el("h3",row.title),el("p",displayDate(row.activity_date)+(row.start_time?" · "+row.start_time+" Uhr":"")+" · "+row.resident_name,"muted"));
      if(row.activity_state!=="current")heading.append(el("span",row.activity_state==="deleted"?"Termin gelöscht":"Frühere Terminversion","tag"));
      change.append(participationTag(row.previous_status),el("span","→"),participationTag(row.status));
      card.append(heading,change,el("p","Erfasst: "+displayChangedTime(row.changed_time)+" · Pflegepersonal · Termin-ID "+row.activity_id,"muted"));list.append(card);
    }
    $("historyPrevious").disabled=data.offset===0;$("historyNext").disabled=data.offset+data.history.length>=data.total;
  }catch(e){if(seq===historySeq&&g===generation){msg.className="error";msg.textContent=e.message;}}
}
$("historyFilters").onsubmit=e=>{e.preventDefault();loadHistory(0);};
$("historyPrevious").onclick=()=>loadHistory(Math.max(0,historyOffset-historyLimit));
$("historyNext").onclick=()=>loadHistory(historyOffset+historyLimit);
for(const id of ["historyStart","historyEnd","historyResident","historyStatus"])$(id).onchange=()=>loadHistory(0);
