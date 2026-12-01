// Interface text in Marathi, Hindi and English. Official status messages come from the backend
// templates; this file holds only the app's own labels.
import type { Lang } from "./api";

export const LANGS: { code: Lang; label: string; speech: string }[] = [
  { code: "mr", label: "मराठी", speech: "mr-IN" },
  { code: "hi", label: "हिंदी", speech: "hi-IN" },
  { code: "en", label: "English", speech: "en-IN" },
];

const strings = {
  appTagline: {
    mr: "प्रत्येक तक्रारीला प्रतिसाद",
    hi: "हर शिकायत का जवाब",
    en: "Not just heard. Answered.",
  },
  greeting: {
    mr: "नमस्कार! तुमची तक्रार लिहा किंवा 🎤 दाबून बोला. तुम्ही तक्रार क्रमांक (उदा. GRV-2026-00001) लिहून स्थितीही पाहू शकता.",
    hi: "नमस्ते! अपनी शिकायत लिखें या 🎤 दबाकर बोलें। आप शिकायत क्रमांक (जैसे GRV-2026-00001) लिखकर स्थिति भी देख सकते हैं।",
    en: "Hello! Type your complaint or press 🎤 and speak. You can also type a complaint number (e.g. GRV-2026-00001) to check its status.",
  },
  placeholder: { mr: "तुमची तक्रार येथे लिहा…", hi: "अपनी शिकायत यहाँ लिखें…", en: "Describe your problem…" },
  send: { mr: "पाठवा", hi: "भेजें", en: "Send" },
  thinking: { mr: "समजून घेत आहे…", hi: "समझ रहे हैं…", en: "Understanding your complaint…" },
  submitting: { mr: "नोंदवत आहे…", hi: "दर्ज कर रहे हैं…", en: "Registering…" },
  listening: { mr: "ऐकत आहे… बोलून झाल्यावर पुन्हा दाबा", hi: "सुन रहे हैं… बोलने के बाद फिर से दबाएँ", en: "Listening… press again when done" },
  transcribing: { mr: "आवाज लिहून घेत आहे…", hi: "आवाज़ लिख रहे हैं…", en: "Turning your voice into text…" },
  micStart: { mr: "बोलून तक्रार द्या", hi: "बोलकर शिकायत करें", en: "Speak your complaint" },
  micStop: { mr: "रेकॉर्डिंग थांबवा", hi: "रिकॉर्डिंग रोकें", en: "Stop recording" },
  micDenied: {
    mr: "मायक्रोफोन वापरता आला नाही. कृपया परवानगी द्या किंवा तक्रार लिहा.",
    hi: "माइक्रोफ़ोन का उपयोग नहीं हो सका। कृपया अनुमति दें या शिकायत लिखें।",
    en: "Couldn't use the microphone. Please allow access or type your complaint.",
  },
  heard: { mr: "मी हे ऐकले:", hi: "मैंने यह सुना:", en: "I heard:" },
  checkHeard: {
    mr: "बरोबर नसल्यास खाली बदला आणि पाठवा.",
    hi: "सही न हो तो नीचे बदलकर भेजें।",
    en: "If that's not right, edit it below and send.",
  },
  problem: { mr: "समस्या", hi: "समस्या", en: "Problem" },
  taluka: { mr: "तालुका", hi: "तालुका", en: "Taluka" },
  locality: { mr: "गाव / भाग", hi: "गाँव / इलाका", en: "Village / area" },
  urgency: { mr: "तातडी", hi: "तात्कालिकता", en: "Urgency" },
  urgencyLow: { mr: "कमी", hi: "कम", en: "Low" },
  urgencyMedium: { mr: "मध्यम", hi: "मध्यम", en: "Medium" },
  urgencyHigh: { mr: "जास्त", hi: "ज़्यादा", en: "High" },
  chooseTaluka: { mr: "तालुका निवडा", hi: "तालुका चुनें", en: "Choose taluka" },
  contact: {
    mr: "मोबाइल किंवा ईमेल (अपडेटसाठी, ऐच्छिक)",
    hi: "मोबाइल या ईमेल (अपडेट के लिए, वैकल्पिक)",
    en: "Mobile or email (for updates, optional)",
  },
  contactNote: {
    mr: "तुमचा नंबर अधिकाऱ्यांना दिसत नाही.",
    hi: "आपका नंबर अधिकारियों को नहीं दिखता।",
    en: "Officers never see your number.",
  },
  edit: { mr: "बदला", hi: "बदलें", en: "Edit" },
  done: { mr: "झाले", hi: "हो गया", en: "Done" },
  submit: { mr: "तक्रार सादर करा", hi: "शिकायत दर्ज करें", en: "Submit complaint" },
  cancel: { mr: "रद्द करा", hi: "रद्द करें", en: "Cancel" },
  safeTitle: { mr: "तुम्ही सुरक्षित आहात ना?", hi: "क्या आप सुरक्षित हैं?", en: "Are you safe?" },
  safeBody: {
    mr: "ही तक्रार गोपनीय ठेवली जाईल. प्रशिक्षित अधिकारी स्वतः तुमच्याशी संपर्क साधतील. तुमची ओळख इतर कर्मचाऱ्यांपासून लपवली जाईल.",
    hi: "यह शिकायत गोपनीय रखी जाएगी। प्रशिक्षित अधिकारी स्वयं आपसे संपर्क करेंगे। आपकी पहचान अन्य कर्मचारियों से छिपाई जाएगी।",
    en: "This complaint will be kept confidential. A trained officer will contact you personally. Your identity is hidden from other staff.",
  },
  call112: { mr: "आपत्कालीन 112", hi: "आपातकाल 112", en: "Emergency 112" },
  call1098: { mr: "बाल हेल्पलाइन 1098", hi: "चाइल्ड हेल्पलाइन 1098", en: "Child helpline 1098" },
  call181: { mr: "महिला हेल्पलाइन 181", hi: "महिला हेल्पलाइन 181", en: "Women helpline 181" },
  knownTitle: { mr: "ही समस्या आधीच नोंदली आहे", hi: "यह समस्या पहले से दर्ज है", en: "We already know about this" },
  knownBody: {
    mr: "जवळपास अशीच तक्रार आधीच सुरू आहे.",
    hi: "आस-पास ऐसी ही शिकायत पर पहले से काम चल रहा है।",
    en: "A similar complaint nearby is already being handled.",
  },
  fileAnyway: { mr: "तरीही माझी तक्रार नोंदवा", hi: "फिर भी मेरी शिकायत दर्ज करें", en: "File mine anyway" },
  registeredTitle: { mr: "तक्रार नोंदवली", hi: "शिकायत दर्ज हुई", en: "Complaint registered" },
  expectedBy: { mr: "अपेक्षित तारीख", hi: "अपेक्षित तारीख", en: "Expected by" },
  status: { mr: "स्थिती", hi: "स्थिति", en: "Status" },
  checkStatus: { mr: "स्थिती पाहा", hi: "स्थिति देखें", en: "Check status" },
  listen: { mr: "ऐका", hi: "सुनें", en: "Listen" },
  noVoice: {
    mr: "या उपकरणावर या भाषेचा आवाज उपलब्ध नाही.",
    hi: "इस डिवाइस पर इस भाषा की आवाज़ उपलब्ध नहीं है।",
    en: "No voice for this language on this device.",
  },
  updates: { mr: "अपडेट", hi: "अपडेट", en: "Updates" },
  fixedQuestion: { mr: "समस्या सुटली का?", hi: "क्या समस्या ठीक हो गई?", en: "Is the problem fixed?" },
  yesConfirm: { mr: "होय, सुटली ✅", hi: "हाँ, ठीक हुई ✅", en: "Yes, fixed ✅" },
  noDispute: { mr: "नाही, आक्षेप ❌", hi: "नहीं, आपत्ति ❌", en: "No, dispute ❌" },
  disputeAsk: {
    mr: "काय चुकले ते थोडक्यात सांगा:",
    hi: "क्या गलत रहा, संक्षेप में बताएँ:",
    en: "Briefly tell us what is still wrong:",
  },
  disputeSend: { mr: "आक्षेप पाठवा", hi: "आपत्ति भेजें", en: "Send dispute" },
  myComplaints: { mr: "माझ्या तक्रारी", hi: "मेरी शिकायतें", en: "My complaints" },
  noComplaints: {
    mr: "या उपकरणावरून अजून तक्रार नोंदवलेली नाही.",
    hi: "इस डिवाइस से अभी तक कोई शिकायत दर्ज नहीं हुई।",
    en: "No complaints filed from this device yet.",
  },
  close: { mr: "बंद करा", hi: "बंद करें", en: "Close" },
  notFound: {
    mr: "हा तक्रार क्रमांक सापडला नाही. कृपया तपासा.",
    hi: "यह शिकायत क्रमांक नहीं मिला। कृपया जाँचें।",
    en: "We couldn't find that complaint number. Please check it.",
  },
  networkError: {
    mr: "सर्व्हरशी संपर्क झाला नाही. थोड्या वेळाने पुन्हा प्रयत्न करा.",
    hi: "सर्वर से संपर्क नहीं हो सका। थोड़ी देर बाद फिर कोशिश करें।",
    en: "Couldn't reach the server. Please try again in a moment.",
  },
  busyError: {
    mr: "सेवा सध्या व्यस्त आहे. कृपया पुन्हा प्रयत्न करा किंवा तक्रार लिहा.",
    hi: "सेवा अभी व्यस्त है। कृपया फिर कोशिश करें या शिकायत लिखें।",
    en: "The service is busy right now. Please try again or type your complaint.",
  },
  degraded: {
    mr: "स्वयंचलित मदत सध्या उपलब्ध नाही; अधिकारी तुमची तक्रार स्वतः वाचतील.",
    hi: "स्वचालित सहायता अभी उपलब्ध नहीं है; अधिकारी आपकी शिकायत स्वयं पढ़ेंगे।",
    en: "Automatic help is unavailable right now; an officer will read your complaint directly.",
  },
  thanksConfirm: { mr: "धन्यवाद! तक्रार बंद केली.", hi: "धन्यवाद! शिकायत बंद की गई।", en: "Thank you! Complaint closed." },
  aiNote: {
    mr: "हे AI ने समजून घेतले आहे — सादर करण्यापूर्वी तपासा.",
    hi: "यह AI की समझ है — दर्ज करने से पहले जाँच लें।",
    en: "This is the AI's understanding — please check before submitting.",
  },
  quickFile: { mr: "नवीन तक्रार", hi: "नई शिकायत", en: "New complaint" },
  quickTrack: { mr: "स्थिती पाहा", hi: "स्थिति देखें", en: "Track complaint" },
  askId: {
    mr: "तुमचा तक्रार क्रमांक लिहा (उदा. GRV-2026-00001).",
    hi: "अपना शिकायत क्रमांक लिखें (जैसे GRV-2026-00001)।",
    en: "Type your complaint number (e.g. GRV-2026-00001).",
  },
  newPrompt: {
    mr: "तुमची समस्या लिहा किंवा 🎤 दाबून सांगा.",
    hi: "अपनी समस्या लिखें या 🎤 दबाकर बताएँ।",
    en: "Describe your problem, or press 🎤 and tell us.",
  },
} satisfies Record<string, Record<Lang, string>>;

export type StringKey = keyof typeof strings;

export function t(key: StringKey, lang: Lang): string {
  return strings[key][lang];
}
