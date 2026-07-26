
"use strict";
const vectorState=document.getElementById("vectorState");
const voiceHold=document.getElementById("voiceHold");
const voiceStatus=document.getElementById("voiceStatus");
const commandText=document.getElementById("commandText");
const executeCommand=document.getElementById("executeCommand");
const notice=document.getElementById("notice");
const actionLog=document.getElementById("actionLog");
const clearLog=document.getElementById("clearLog");
const aiText=document.getElementById("aiText");
const askGwendolyn=document.getElementById("askGwendolyn");
const aiPreview=document.getElementById("aiPreview");
const executeProposal=document.getElementById("executeProposal");
const clearProposal=document.getElementById("clearProposal");
const requireApproval=document.getElementById("requireApproval");
const approvalMode=document.getElementById("approvalMode");
const logEntries=[];

function addLog(message){
  logEntries.unshift(`${new Date().toLocaleTimeString()} · ${message}`);
  while(logEntries.length>20)logEntries.pop();
  actionLog.textContent=logEntries.length?logEntries.join("\\n"):"No actions yet.";
}
function showNotice(message,warn=false){
  notice.textContent=message;
  notice.className="notice"+(warn?" warn":"");
}
async function jsonFetch(url,options={}){
  const response=await fetch(url,{cache:"no-store",...options});
  const raw=await response.text();
  let data={};
  try{data=JSON.parse(raw)}catch(_){throw new Error(raw||`HTTP ${response.status}`)}
  if(!response.ok)throw new Error(data.detail||data.error||raw);
  return data;
}
async function refreshVectorState(){
  try{
    const state=await jsonFetch("/api/status");
    vectorState.textContent=state.neutral_latched
      ?"Vector connected · Hard Neutral latched"
      :state.restim_connected
        ?"Vector and ReStim connected"
        :"Vector connected · ReStim waiting";
  }catch(e){
    vectorState.textContent="Vector API unavailable";
  }
}
async function executeBoundedCommand(source="text"){
  const instruction=commandText.value.trim();
  if(!instruction){
    showNotice("Enter or speak one supported bounded command.",true);
    return;
  }
  executeCommand.disabled=true;
  try{
    let result=await jsonFetch("/api/gwendolyn/darling-command",{
      method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:instruction,source})
    });
    if(!result.executed && !result.ambiguous){
      result=await jsonFetch("/api/gwendolyn/texture-command",{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:instruction,source})
      });
    }
    if(!result.executed){
      showNotice(`Clarification required: ${result.clarification}`,true);
      addLog(`Clarification · ${instruction}`);
      return;
    }
    showNotice(`Executed: ${result.label}.\\n${result.summary||""}`);
    addLog(`${source==="voice"?"Voice":"Text"} → ${result.label}`);
  }catch(e){
    showNotice(`Command failed: ${e.message}`,true);
    addLog(`Rejected · ${instruction}`);
  }finally{
    executeCommand.disabled=false;
    refreshVectorState();
  }
}
executeCommand.addEventListener("click",()=>executeBoundedCommand("text"));
commandText.addEventListener("keydown",e=>{
  if(e.key==="Enter"){
    e.preventDefault();
    executeBoundedCommand("text");
  }
});
clearLog.addEventListener("click",()=>{
  logEntries.length=0;
  actionLog.textContent="No actions yet.";
});


function updateApprovalMode(){
  approvalMode.textContent=requireApproval.checked
    ?"Clear proposals wait for approval"
    :"Clear bounded proposals execute automatically";
  executeProposal.style.display=requireApproval.checked?"":"none";
}
requireApproval.addEventListener("change",updateApprovalMode);
updateApprovalMode();

let pendingProposal=null;
async function requestAIInterpretation(source="text"){
  const instruction=aiText.value.trim();
  if(!instruction){
    aiPreview.textContent="Enter a natural-language texture request.";
    aiPreview.className="notice warn";
    return;
  }
  pendingProposal=null;
  executeProposal.disabled=true;
  askGwendolyn.disabled=true;
  askGwendolyn.textContent="Asking…";
  aiPreview.textContent="Gwendolyn is interpreting the request…";
  aiPreview.className="notice";
  try{
    const result=await jsonFetch("/api/gwendolyn/ai/interpret",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({text:instruction})
    });
    const timing=`${Number(result.latency_ms||0).toFixed(0)} ms`;
    if(!result.proposal_available){
      if(result.no_action){
        aiPreview.textContent=`No control change (${timing}): ${result.response}`;
        aiPreview.className="notice";
        addLog(`${source==="voice"?"Voice AI":"AI"} no action · ${instruction}`);
      }else{
        aiPreview.textContent=`Clarification required (${timing}): ${result.clarification}`;
        aiPreview.className="notice warn";
        addLog(`${source==="voice"?"Voice AI":"AI"} clarification · ${instruction}`);
      }
      return;
    }
    pendingProposal=result.proposal;
    addLog(`${source==="voice"?"Voice AI":"AI"} proposed → ${pendingProposal.label}`);
    if(requireApproval.checked){
      aiPreview.textContent=`Proposed: ${pendingProposal.label}.\n${pendingProposal.explanation}\nNothing has been executed.`;
      aiPreview.className="notice";
      executeProposal.disabled=false;
    }else{
      aiPreview.textContent=`Clear bounded proposal: ${pendingProposal.label}.\nExecuting automatically…`;
      aiPreview.className="notice";
      await executeAIProposal("auto");
    }
  }catch(e){
    aiPreview.textContent=`AI interpretation failed: ${e.message}`;
    aiPreview.className="notice warn";
    addLog(`${source==="voice"?"Voice AI":"AI"} failed · ${instruction}`);
  }finally{
    askGwendolyn.disabled=false;
    askGwendolyn.textContent="Ask Gwendolyn";
  }
}
async function executeAIProposal(mode="manual"){
  if(!pendingProposal)return;
  executeProposal.disabled=true;
  try{
    const result=await jsonFetch("/api/gwendolyn/action",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({action:pendingProposal.action,source:"ai"})
    });
    aiPreview.textContent=`Executed: ${result.label}.\\n${result.summary||""}`;
    aiPreview.className="notice";
    addLog(`${mode==="auto"?"AI auto-executed":"AI executed"} → ${result.label}`);
    pendingProposal=null;
  }catch(e){
    aiPreview.textContent=`Proposal execution failed: ${e.message}`;
    aiPreview.className="notice warn";
    addLog(`AI execution rejected`);
  }finally{
    refreshVectorState();
  }
}
askGwendolyn.addEventListener("click",()=>requestAIInterpretation("text"));
aiText.addEventListener("keydown",e=>{
  if(e.key==="Enter"){
    e.preventDefault();
    requestAIInterpretation("text");
  }
});
executeProposal.addEventListener("click",()=>executeAIProposal("manual"));
clearProposal.addEventListener("click",()=>{
  aiText.value="";
  pendingProposal=null;
  executeProposal.disabled=true;
  aiPreview.textContent="No AI interpretation requested yet.";
  aiPreview.className="notice";
});
let stream=null,recorder=null,chunks=[],busy=false;
async function beginVoice(e){
  if(busy||recorder)return;
  e?.preventDefault?.();
  try{
    stream=await navigator.mediaDevices.getUserMedia({audio:true});
    chunks=[];
    const choices=["audio/webm;codecs=opus","audio/webm","audio/ogg;codecs=opus"];
    const mime=choices.find(t=>MediaRecorder.isTypeSupported?.(t))||"";
    recorder=new MediaRecorder(stream,mime?{mimeType:mime}:undefined);
    recorder.ondataavailable=event=>{
      if(event.data&&event.data.size)chunks.push(event.data);
    };
    recorder.onstop=async()=>{
      voiceHold.classList.remove("recording");
      const type=recorder?.mimeType||"audio/webm";
      recorder=null;
      stream?.getTracks().forEach(track=>track.stop());
      stream=null;
      const blob=new Blob(chunks,{type});
      chunks=[];
      if(blob.size<500){
        voiceStatus.textContent="No usable speech recorded";
        voiceHold.textContent="Hold to speak";
        return;
      }
      busy=true;
      voiceHold.disabled=true;
      voiceHold.textContent="Transcribing…";
      voiceStatus.textContent="Transcribing one texture command…";
      try{
        const form=new FormData();
        form.append("audio",blob,"gwendolyn-texture.webm");
        const response=await fetch("/api/companion/ai/transcribe",{
          method:"POST",
          body:form
        });
        const raw=await response.text();
        let data={};
        try{data=JSON.parse(raw)}catch(_){throw new Error(raw||"Transcription failed")}
        if(!response.ok)throw new Error(data.detail||data.error||raw);
        const transcript=data.text||"";
        commandText.value=transcript;
        aiText.value=transcript;
        voiceStatus.textContent=`Heard: “${transcript}” · asking Gwendolyn`;
        addLog(`Voice transcript → ${transcript}`);
        await requestAIInterpretation("voice");
      }catch(err){
        voiceStatus.textContent=`Voice failed: ${err.message}`;
        showNotice(`Voice command failed: ${err.message}`,true);
      }finally{
        busy=false;
        voiceHold.disabled=false;
        voiceHold.textContent="Hold to speak";
      }
    };
    recorder.start();
    voiceHold.classList.add("recording");
    voiceHold.textContent="Release to execute";
    voiceStatus.textContent="Listening…";
  }catch(err){
    voiceStatus.textContent=`Microphone unavailable: ${err.message}`;
  }
}
function endVoice(e){
  e?.preventDefault?.();
  if(recorder&&recorder.state==="recording")recorder.stop();
}
voiceHold.addEventListener("pointerdown",beginVoice);
voiceHold.addEventListener("pointerup",endVoice);
voiceHold.addEventListener("pointercancel",endVoice);
voiceHold.addEventListener("pointerleave",e=>{
  if(recorder?.state==="recording")endVoice(e);
});
refreshVectorState();
setInterval(refreshVectorState,1500);
