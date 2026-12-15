// Hindi dictation via the browser's own speech service. In Chrome the audio
// goes to Google, so this only appears when the office has switched it on.
export function addMic(box: HTMLTextAreaElement) {
  const SR = (window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition;
  if (!SR || box.dataset.mic) return;
  box.dataset.mic = "1";
  const b = document.createElement("button");
  b.type = "button";
  b.className = "btn-quiet mt-2 w-full";
  const idle = "🎤 बोलकर लिखें · Speak";
  b.textContent = idle;
  let rec: any = null;
  b.addEventListener("click", () => {
    if (rec) return rec.stop();
    rec = new SR();
    rec.lang = "hi-IN"; rec.continuous = true;
    rec.onresult = (e: any) => {
      for (let i = e.resultIndex; i < e.results.length; i++)
        if (e.results[i].isFinal) box.value += (box.value && !/\s$/.test(box.value) ? " " : "") + e.results[i][0].transcript.trim();
    };
    rec.onerror = (e: any) => { if (e.error === "not-allowed") b.textContent = "माइक की अनुमति दें · Allow the microphone"; };
    rec.onend = () => { rec = null; if (b.textContent!.startsWith("⏹")) b.textContent = idle; };
    rec.start();
    b.textContent = "⏹ सुन रहे हैं… रोकने के लिए दबाएँ";
  });
  box.after(b);
}
