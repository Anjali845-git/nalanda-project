// English view of the interface. The pages are written in Hindi (often with the
// English beside it); in English mode this rewrites what's on screen as it appears.
// Letter text and anything people typed are left alone.

export const isEn = (() => {
  try { return localStorage.getItem("ngis-lang") === "en"; } catch { return false; }
})();

const D = /[ऄ-हक़-ॡ]/; // has Devanagari letters
const L = /[A-Za-z]/;

// Hindi-only strings. Keys have no leading emoji or symbols.
const WORDS: Record<string, string> = {
  "खोजें": "Search", "अनुमंडल": "Subdivision", "दिन बाकी": "days left", "निपटाया": "Resolved", "पढ़ रहे हैं…": "Reading…",
  "विभाग चुनें": "Pick department", "ज़रूरी": "Urgent", "जाँचें": "Check", "नया": "New", "ज़रूरी मामला": "urgent case",
  "कॉल": "Call", "पत्र प्रिंट": "Letter printed", "ईमेल": "Email", "कॉल करें": "Call", "पत्र बनाएँ": "Make letter",
  "इस विभाग का अधिकारी अभी नहीं जोड़ा।": "No officer added for this department yet.", "अधिकारी जोड़ें": "Add an officer",
  "फ़ोन के कैमरे से स्कैन करें — नंबर अपने आप डायल होगा।": "Scan with your phone's camera and the number dials itself.",
  "भेजें": "Send", "SDO के “हाँ” कहते ही यह सूची में आ जाएगा।": "It joins the list as soon as the SDO approves it.",
  "ज़िले को भेजें": "Send to the district",
  "सहमति वापस ली गई — निजी जानकारी हटा दी गई।": "Consent was withdrawn and personal details were erased.",
  "AI का सुझाव है — फ़ैसला आपका।": "An AI suggestion. You decide.",
  "जवाब नहीं आया": "No reply yet", "जवाब का इंतज़ार है": "Waiting for a reply", "जवाब आया": "Reply received", "हिंदी": "Hindi",
  "AI ने लिखा है — भेजने से पहले पढ़ लें।": "Written by AI. Read it before sending.",
  "तैयार नमूना है — जो चाहें बदल लें।": "A ready template. Change anything you like.",
  "ईमेल में खोलें": "Open in email", "मैंने भेज दिया": "I sent it", "जवाब आ गया": "Reply came", "याद दिलाएँ": "Send a reminder",
  "देख लें, ठीक लगे तो “भेजें” दबाएँ": "Have a look, and press Send if it's right",
  "नाम, पाठ और फ़ोटो हमेशा के लिए हट जाएँगे — पक्का? फिर दबाएँ": "Name, text and photo will be erased forever. Sure? Press again",
  "सोच रहे हैं…": "Thinking…", "7 दिन में जवाब न आया तो याद दिलाएँगे": "We'll remind you if there's no reply in 7 days",
  "हाँ, जोड़ें": "Yes, add", "AI का अनुवाद है — ज़रूरी बातें मूल पत्र से मिला लें।": "AI translation. Check important details against the original.",
  "AI पत्र पढ़ रहा है… यह पेज अपने आप बदल जाएगा।": "AI is reading the letter… this page will update by itself.",
  "यह पत्र किस बारे में है?": "What is this letter about?", "हाँ, सही है": "Yes, that's right", "बदलें": "Change",
  "नाम": "Name", "फ़ोन": "Phone", "गाँव": "Village", "प्रखंड": "Block", "पत्र की तारीख": "Letter date", "मिला": "Received", "टाइप": "Typed", "कंप्यूटर": "Computer",
  "विभाग बदला — धन्यवाद, सिस्टम इससे सीखेगा": "Department changed. The system will learn from this",
  "अलग किया": "Separated", "अनुवाद हो रहा है…": "Translating…", "धन्यवाद!": "Thank you!", "मामला": "Case",
  "बड़ा देखें": "Open full size",
  "किस विभाग में कितने मामले खुले हैं, और कितनों में देर हो गई।": "Open and late cases in each department.",
  "समय पर": "On time", "अधिकारी का नंबर जोड़ें": "Add the officer's number", "कोई मामला खुला नहीं": "",
  "नमस्ते": "Hello", "नया पत्र जोड़ें": "Add a letter", "आज के काम": "Today's work", "आज": "Today",
  "याद-पत्र तैयार रखे जाते हैं — मामला खोलें, “🔔 याद दिलाएँ” दबाएँ, पढ़ें और भेजें।": "Reminders are prepared for you: open the case, press “🔔 Send a reminder”, read it and send.",
  "सभी खुले →": "All open →", "समझ गया ✓": "Got it ✓",
  "फ़ोन के कैमरे से यह QR स्कैन करें": "Scan this QR with your phone's camera",
  "फ़ोन का कैमरा खोलें, QR की तरफ़ करें": "Open the phone camera and point it at the QR",
  "जो लिंक आए उसे खोलें — बस, फ़ोन जुड़ गया": "Open the link that appears. The phone is now linked",
  "पत्र की फ़ोटो लें — यहाँ अपने आप आ जाएगी": "Photograph the letter. It appears here by itself",
  "यह QR अभी सिर्फ़ इसी कंप्यूटर पर चलेगा (localhost)। फ़ोन के लिए वेबसाइट का असली HTTPS पता चाहिए।": "This QR only works on this computer for now (localhost). Phones need the site to be online with HTTPS.",
  "कंप्यूटर से फ़ोटो चुनें": "Choose a photo from the computer", "पत्र टाइप करें": "Type a letter",
  "लाइव": "Live", "जुड़ रहा है…": "Connecting…", "कुछ नहीं मिला": "", "आज कोई काम बाकी नहीं": "", "अभी कोई पत्र नहीं": "",
  "किसी भी मामले पर क्लिक करें — असली पत्र की फ़ोटो और पूरी जानकारी वहीं है।": "Click any case to see the letter's photo and all its details.",
  "अगर विभाग गलत लगे, मामले में जाकर एक क्लिक में बदलें — सिस्टम आपसे सीखता है।": "If the department looks wrong, change it in one click. The system learns from you.",
  "फ़ोन पर QR एक बार स्कैन करने के बाद ‘होम स्क्रीन पर जोड़ें’ दबाएँ — फिर रोज़ बस 📷 NGIS खोलें।": "After scanning the QR once, add it to the phone's home screen. Then just open 📷 NGIS each day.",
  "नेटवर्क न हो तब भी फ़ोटो लें — फ़ोन उन्हें संभाल कर रखेगा और नेटवर्क आते ही भेज देगा।": "Take photos even with no signal. The phone keeps them and sends them when the network is back.",
  "ऊपर 🔍 खोजें से नाम, गाँव या केस नंबर से कोई भी पुराना मामला ढूँढें।": "Use 🔍 Search at the top to find any old case by name, village or case number.",
  "टीम में आप क्लर्क जोड़ सकते हैं और जुड़े हुए फ़ोन देख/हटा सकते हैं।": "On the Team page you can add clerks and see or remove linked phones.",
  "अग्रेषण पत्र": "Forwarding letter", "प्रिंट / PDF": "Print / PDF",
  "पत्र पर क्लिक करके कुछ भी बदल सकते हैं। PDF के लिए प्रिंट में “Save as PDF” चुनें।": "Click the letter to edit anything. For a PDF, choose “Save as PDF” when printing.",
  "लॉग इन": "Log in", "शिकायत सहायक": "Grievance assistant", "पासवर्ड भूल गए? अपने SDO या ज़िला एडमिन से कहें।": "Forgot your password? Ask your SDO or district admin.",
  "जवाब सिर्फ़ उन काग़ज़ों से आता है जो आपके दफ़्तर ने यहाँ जोड़े हैं।": "Answers come only from documents your office has added here.",
  "PDF, फ़ोटो या .txt": "PDF, photo or .txt", "AI का जवाब · नीचे स्रोत से मिला लें": "AI answer. Check it against the sources below",
  "अपने दफ़्तर के हिसाब से बदल लें। नए मामलों पर लागू होगा।": "Set these to suit your office. Applies to new cases.",
  "नहीं": "No", "हो गया": "Done", "दिन": "days", "महीने का हिसाब": "Monthly statement", "लाइसेंस सहेजें": "Save licence",
  "जब तय हो, यहाँ लिखें": "Enter it once decided",
  "आए पत्र": "Received", "निपटे": "Resolved", "AI पढ़े": "AI reads", "अनुवाद": "Translations", "सुझाव": "Suggestions",
  "सब ठीक है?": "Status", "फ़ोटो पढ़ने वाला AI जुड़ा है": "Photo-reading AI is connected",
  "फ़ोटो पढ़ने वाला AI जुड़ा नहीं है — पत्र एक बटन से दर्ज होते हैं": "Photo-reading AI isn't connected. Letters are filed with one tap",
  "ईमेल, सुझाव और जवाब वाला AI जुड़ा है": "AI for emails, suggestions and answers is connected",
  "ईमेल और सुझाव बिना AI के, तैयार नियमों से चल रहे हैं": "Emails and suggestions are running on templates and rules, without AI",
  "हिलसा अनुमंडल": "Hilsa Subdivision", "विश्लेषण": "", "योजना बुद्धिमत्ता": "",
  "आज क्या करना है, कौन-सा मामला देर में है, और कहाँ नज़र चाहिए।": "What to do today, which cases are late, and where to look.",
  "शिकायतें कहाँ से आ रही हैं, किस विभाग को जा रही हैं, और हर महीने कितनी निपटीं।": "Where letters come from, which department they go to, and how many are resolved each month.",
  "हर श्रेणी की केंद्रीय और बिहार की योजनाएँ, किसे लिखना है, और मामला ऊपर कैसे जाएगा।": "Central and Bihar schemes for each category, who to write to, and how a case escalates.",
  "किसी प्रखंड पर क्लिक करें — उसके मामले नीचे दिखेंगे।": "Click a block to see its cases below.",
  "बिहार सरकार": "Government of Bihar", "शिकायत रजिस्टर": "Complaint Register", "रजिस्टर · Register": "Register", "हर दर्ज शिकायत · खोलें और विवरण व पत्र देखें।": "Every registered complaint. Open one for its details and letter.",
  "सिस्टम विवरण · System brief —": "System brief —", "प्रबंधन · Manage": "Manage", "आज का सार · Today's Brief": "Today's Brief", "शिकायत रजिस्टर · Complaints": "Complaints",
  "पत्र जोड़ें · Field Capture": "Field Capture", "योजनाएँ · Scheme Intelligence": "Scheme Intelligence", "मेनू · Menu": "Menu", "रजिस्टर · Cases": "Cases", "योजनाएँ · Schemes": "Schemes", "आज का सार · Brief": "Brief",
  "OCR इंजन · OCR Engine": "OCR Engine", "OCR सक्रिय · reading photos": "OCR active · reading photos", "OCR निष्क्रिय · not connected": "OCR off · not connected",
  "स्वागत है": "Welcome", "हर पत्र, एक आवाज़": "", "प्रवेश करें · Sign in": "Sign in",
  "टीम": "Team", "कुल पत्र": "", "विभाग चुनना बाकी": "", "AI की कतार में": "", "AI से नहीं पढ़े गए": "", "माँगें": "", "गड़बड़ियाँ": "", "रफ़्तार": "", "मिनट से चालू": "",
  "हिलसा": "Hilsa", "राजगीर": "Rajgir", "बिहारशरीफ": "Biharsharif", "ये फ़ोन सिर्फ़ फ़ोटो भेज सकते हैं, कुछ पढ़ नहीं सकते। खो जाए तो यहाँ से हटा दें।": "These phones can only send photos and can't read anything. Remove one here if it's lost.",
  "एक बार जोड़ें — फिर हर मामले में कॉल, पत्र और ईमेल एक क्लिक में।": "Add them once, then call, write or email from any case in one click.",
  "पासवर्ड (8+ अक्षर)": "Password (8+ characters)", "हिंदी नाम · हिलसा": "Name in Hindi",
  "ज़िला एडमिन": "District admin", "क्लर्क": "Clerk", "हटाएँ": "Remove", "हटाया गया": "removed",
  "कोई फ़ोन नहीं जुड़ा। होम पर “📷 नया पत्र जोड़ें” दबाकर QR स्कैन करें।": "No phones linked. Press “📷 Add a letter” on the home page and scan the QR.",
  "यह फ़ोन हटाएँ? उससे अब फ़ोटो नहीं आएँगी।": "Remove this phone? It won't be able to send photos.",
  "हटाया": "Removed", "इस व्यक्ति का खाता बंद करें? उनके फ़ोन भी हट जाएँगे।": "Close this person's account? Their phones will be removed too.", "बंद किया": "Account closed",
  "अभी कोई अधिकारी नहीं जोड़ा।": "No officers added yet.", "यह अधिकारी हटाएँ?": "Remove this officer?",
  "अभी कम पत्र जाँचे गए हैं — 30+ के बाद यह आँकड़ा भरोसेमंद होगा।": "Only a few letters checked so far. This number becomes reliable after 30.",
  "मामलों में “✓ हाँ, सही है” या “बदलें” दबाते रहें — यहाँ असली आँकड़ा दिखेगा।": "Keep pressing “✓ Yes, that's right” or “Change” on cases and the real number will show here.",
  "हर महीने · Month by month": "Month by month",
  "फ़ोटो पढ़े": "Photos read", "ईमेल लिखे": "Emails written", "सुझाव और जवाब": "Suggestions & answers", "AI खोज": "AI search",
  "एक ही समस्या के पत्र साथ दिखाता है": "Shows letters about the same problem together",
  "मिलते-जुलते नए पत्र वैसे ही छाँटता है": "Sorts similar new letters the same way",
  "बटन दबाने पर पत्र Gemini AI को जाता है; पहचाने गए नाम और नंबर छिपाकर": "When pressed, the letter goes to Gemini AI, with recognised names and numbers hidden",
  "WhatsApp बटन": "WhatsApp button", "भेजने से पहले WhatsApp में आप देखते हैं; नागरिक का नाम नहीं जाता": "You see it in WhatsApp before sending. The citizen's name isn't included",
  "अधिकारी को ईमेल लिखने में मदद, और जवाब न आने पर याद दिलाना": "Helps write to the officer and reminds you if there's no reply",
  "मामले पर अगला कदम सुझाता है; कुछ भी ख़ुद नहीं भेजता": "Suggests the next step on a case. Never sends anything itself",
  "ध्यान दें: Chrome में आवाज़ Google को जाती है": "Note: in Chrome, the audio goes to Google",
  "कार्यालय जोड़ा": "Office added", "सुन रहे हैं… रोकने के लिए दबाएँ": "Listening… press to stop",
  // next steps written by the server when AI is off
  "यह मामला निपट चुका है। अभी कुछ नहीं करना।": "This case is resolved. Nothing to do.",
  "पहले देख लें कि विभाग सही चुना गया है।": "First check that the department is right.",
  "समय सीमा निकल चुकी है — इसे आज ही उठाएँ।": "The deadline has passed. Take this up today.",
  "अधिकारी का जवाब नहीं आया — “याद दिलाएँ” दबाकर दोबारा लिखें।": "The officer hasn't replied. Press “Send a reminder” to write again.",
  "जवाब आ चुका है — काम हुआ हो तो मामले को “निपटाया” करें।": "A reply has come. If the work is done, mark the case Resolved.",
  "इस विभाग का अधिकारी “टीम” पेज पर जोड़ें, फिर उन्हें लिखें।": "Add this department's officer on the Team page, then write to them.",
  "अधिकारी को ईमेल लिखें या पत्र बनाकर भेजें।": "Email the officer, or make a letter and send it.",
  "इसी समस्या के और पत्र भी हैं — सबको एक साथ भेजें।": "There are other letters about this problem. Send them together.",
};

// Strings with a number or a date in the middle.
const PATTERNS: [RegExp, string][] = [
  [/(\d+) पत्र आपकी मदद चाहते हैं · need a quick check/g, "$1 letters need a quick check"],
  [/कुल (\d+) शिकायतें · आज (\d+) प्राप्त · सर्वाधिक:/g, "$1 complaints · $2 received today · most:"], [/· प्रमुख श्रेणी:/g, "· top category:"], [/· (\d+) अत्यावश्यक · निराकरण दर/g, "· $1 high priority · resolution rate"],
  [/(\d+) दिन बाकी/g, "$1 days left"], [/(\d+) दिन का लक्ष्य/g, "$1-day target"],
  [/(\d+) देर से/g, "$1 late"], [/(\d+) जल्द/g, "$1 due soon"],
  [/भेजा (.+), जवाब (.+) तक/g, "sent $1, reply due $2"],
  [/यही समस्या (\d+) पत्रों में है/g, "Same problem in $1 letters"],
  [/अधिकारी को लिखा जा चुका है — (.+) तक जवाब का इंतज़ार करें।/g, "The officer has been written to. Wait for a reply until $1."],
  [/(\d+) फ़ोन पहले से जुड़े हैं — फ़ोन पर 📷 NGIS खोलें और फ़ोटो लें/g, "$1 phone(s) already linked. Open 📷 NGIS on the phone and take a photo"],
  [/जाँचे गए (\d+) में से (\d+) सही · (\d+) दिन, कुल (\d+) पत्र/g, "$2 of $1 checked were right · $3 days, $4 letters"],
  [/AI ने (\d+) फ़ोटो पढ़े; (\d+) का पाठ लोगों ने सुधारा \((\d+) दिन\)।/g, "AI read $1 photos; people corrected the text of $2 ($3 days)."],
  [/सबसे ज़्यादा सुधार:/g, "Most corrected:"], [/जोड़ा (.+) · आख़िरी बार/g, "added $1 · last used"],
  [/पन्ना (\d+)/g, "page $1"],
  [/· .+ · (.+) अनुमंडल/g, "· $1 Subdivision"], [/ — फ़ोन से फ़ोटो लें/g, " — take a photo with your phone"],
  [/आज AI · AI today:/g, "AI today:"], [/फ़ोटो पढ़े/g, "Photos read"], [/अनुवाद (?=\d)/g, "Translations "], [/ईमेल लिखे/g, "Emails written"],
  [/सुझाव और जवाब/g, "Suggestions & answers"], [/AI खोज/g, "AI search"], [/सालाना/g, "a year"], [/महीना\)/g, "a month)"],
  [/NGIS दफ़्तर लाइसेंस, एक साल,/g, "NGIS office licence, one year, until"], [/^\s*तक\s*$/g, ""],
];

const LEAD = /^([^\p{L}\p{N}“]*)([\s\S]*?)(\s*)$/u;

function text(s: string): string {
  if (!D.test(s)) return s;
  const [, lead, core, tail] = s.match(LEAD)!;
  if (core in WORDS) return lead + WORDS[core] + tail;
  let out = s;
  for (const [re, to] of PATTERNS) out = out.replace(re, to);
  if (!D.test(out)) return out;
  // "हिंदी · English": keep the parts without Hindi.
  const parts = out.split(" · ");
  if (parts.length > 1) {
    const kept = parts.filter((p) => !D.test(p) && L.test(p));
    if (kept.length) return (D.test(lead) ? "" : lead) + kept.join(" · ").replace(lead, "") + tail;
  }
  const [, l2, c2, t2] = out.match(LEAD)!;
  return c2 in WORDS ? l2 + WORDS[c2] + t2 : out;
}

const SKIP = "script, style, textarea, .whitespace-pre-wrap, [data-raw], #lang";

function node(n: Text) {
  const s = n.data;
  if (!D.test(s) || n.parentElement?.closest(SKIP)) return;
  // Hindi followed by an element holding its English ("विभाग <span>· Departments</span>"):
  // drop the Hindi and let the English stand alone.
  let sib = n.nextSibling;
  while (sib && sib.nodeType === 3 && !(sib as Text).data.trim()) sib = sib.nextSibling;
  const next = sib instanceof HTMLElement && sib.tagName === "SPAN" && !sib.id ? sib.textContent ?? "" : "";
  if (!L.test(s) && L.test(next) && !D.test(next)) {
    n.data = s.match(LEAD)![1];
    const first = sib!.firstChild;
    if (first?.nodeType === 3) (first as Text).data = (first as Text).data.replace(/^\s*·\s*/, "");
    (sib as HTMLElement).classList.remove("hidden");
    return;
  }
  // A button with a big Hindi label over a small English one.
  const label = n.parentElement?.tagName === "SPAN" && n.parentElement.parentElement?.tagName === "BUTTON"
    ? n.parentElement.nextElementSibling?.textContent ?? "" : "";
  if (label && L.test(label) && !D.test(label) && !L.test(s)) { n.data = s.match(LEAD)![1]; return; }
  const t = text(s);
  if (t !== s) n.data = t;
}

function sweep(root: Node) {
  if (root.nodeType === 3) return node(root as Text);
  if (!(root instanceof Element || root instanceof Document)) return;
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const all: Text[] = [];
  while (w.nextNode()) all.push(w.currentNode as Text);
  all.forEach(node);
  const els = [...(root as Element).querySelectorAll("[placeholder], [title]")];
  for (const el of els) for (const a of ["placeholder", "title"]) {
    const v = el.getAttribute(a);
    if (!v || !D.test(v)) continue;
    let t = text(v);
    if (D.test(t)) t = ""; // an example in Hindi: better empty than untranslated
    el.setAttribute(a, t);
  }
}

export function start() {
  document.querySelectorAll<HTMLButtonElement>("[data-lang-toggle]").forEach((b) => {
    b.textContent = isEn ? "हिंदी" : "English";
    b.addEventListener("click", () => {
      try { localStorage.setItem("ngis-lang", isEn ? "hi" : "en"); } catch { return; }
      location.reload();
    });
  });
  if (!isEn) return;
  document.documentElement.lang = "en";
  const ask = window.confirm.bind(window);
  window.confirm = (m?: string) => ask(m ? text(m) : m);
  document.title = text(document.title);
  sweep(document.body);
  new MutationObserver((ms) => {
    for (const m of ms) {
      if (m.type === "characterData") node(m.target as Text);
      else m.addedNodes.forEach(sweep);
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
}
