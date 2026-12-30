/* The page in two languages: English at /, Spanish (Puerto Rico) at /es.
   The questions and answer choices come from the server already translated (app/spanish.py); this file holds
   the page's own wording. Lines Mia says aloud must match her recordings (mia-studio/lines_es.txt). */
const LANG = /^\/es\/?$/.test(location.pathname) ? "es" : "en";

const SPANISH = {
  "Nurse Mia": "Enfermera Mia",
  "Hello, I'm Nurse Mia.": "Hola, soy la enfermera Mia.",
  "Annual Wellness Visit": "Visita anual de bienestar",
  "Annual Wellness Visit · Nurse Mia": "Visita anual de bienestar · Enfermera Mia",
  "Start": "Comenzar",
  "Continue": "Continuar",
  "Chat": "Chat",
  "Video": "Video",
  "Switch to chat": "Cambiar a chat",
  "Switch to video": "Cambiar a video",
  "Go back one question": "Regresar una pregunta",
  "Interview progress": "Progreso de la entrevista",
  "Interview": "Entrevista",
  "You are not alone. Please tell a staff member now.": "No está solo. Por favor avise ahora a un miembro del personal.",
  "You can also call or text": "También puede llamar o enviar un mensaje de texto al",
  "(Suicide & Crisis Lifeline), or call": "(Línea de Prevención del Suicidio y Crisis), o llamar al",
  "if you are in immediate danger.": "si está en peligro inmediato.",

  "Allow your microphone": "Permita el uso del micrófono",
  "Choose Allow when your browser asks.": "Elija Permitir cuando su navegador se lo pida.",
  "The microphone is off, so please tap or type your answers.": "El micrófono está apagado. Toque o escriba sus respuestas.",
  "The microphone stopped. Please reload the page.": "El micrófono se detuvo. Vuelva a cargar la página.",
  "I couldn't hear that. Please type it.": "No pude oírle. Por favor escríbalo.",
  "I couldn't hear that. Trying again…": "No pude oírle. Intentando otra vez…",
  "Mia is speaking…": "Mia está hablando…",
  "Listening…": "Escuchando…",
  "Listening… or type below": "Escuchando… o escriba abajo",
  "I'm hearing you…": "Le estoy oyendo…",
  "One moment…": "Un momento…",
  "Tap or type your answer.": "Toque o escriba su respuesta.",
  "You said: “{words}”": "Usted dijo: “{words}”",
  "You said: {words}": "Usted dijo: {words}",

  "What is your full name?": "¿Cuál es su nombre completo?",
  "What is your date of birth?": "¿Cuál es su fecha de nacimiento?",
  "Is that right?": "¿Es correcto?",
  "Thank you. ": "Gracias. ",
  "Thank you.": "Gracias.",
  "Thank you, {name}.": "Gracias, {name}.",
  "Nice to meet you, {name}.": "Mucho gusto, {name}.",
  "Full name": "Nombre completo",
  "Type your full name": "Escriba su nombre completo",
  "Enter your full name using letters.": "Escriba su nombre completo con letras.",
  "Date of birth": "Fecha de nacimiento",
  "MM/DD/YYYY": "MM/DD/AAAA",
  "Month, day, year. For example 03/14/1948": "Mes, día y año. Por ejemplo 03/14/1948",
  "Enter month, day and year, for example 03/14/1948.": "Escriba el mes, el día y el año, por ejemplo 03/14/1948.",
  "That date doesn't look right. Please check it.": "Esa fecha no parece correcta. Por favor revísela.",
  "Please check your details.": "Por favor revise sus datos.",
  "Name": "Nombre",
  "Start interview": "Comenzar entrevista",
  "Edit name": "Cambiar nombre",
  "Edit date of birth": "Cambiar fecha",
  // Said aloud. In Spanish her voice is recorded ahead, so she can't say the patient's own words: they are on screen.
  "Your date of birth is {date}. Is that right?": "¿Es correcto?",
  "Did you say {words}? Is that right?": "¿Es correcto?",
  "You said: {words}. Is that right?": "¿Es correcto?",

  "Take your time. I'm listening.": "Tómese su tiempo. Le escucho.",
  "Sorry, I didn't catch that.": "Perdón, no le entendí.",
  "Please ask a staff member.": "Por favor pregunte a un miembro del personal.",
  "This is the first question.": "Esta es la primera pregunta.",
  "You're not alone. Please tell a staff member now. You can also call or text 9 8 8.":
    "No está solo. Por favor avise ahora a un miembro del personal. También puede llamar o enviar un mensaje de texto al 9 8 8.",
  "You're not alone. Please tell a staff member now.": "No está solo. Por favor avise ahora a un miembro del personal.",
  "Thank you. Your responses have been submitted to your care team.": "Gracias. Sus respuestas se han enviado a su equipo de atención.",
  "Please say it again, or tap an answer.": "Por favor dígalo otra vez, o toque una respuesta.",
  "Did you mean “{choice}”? Say yes or no.": "¿Quiso decir “{choice}”? Diga sí o no.",
  " and ": " y ",
  "Saving…": "Guardando…",
  "Send answer": "Enviar respuesta",
  "Choose at least one answer to continue.": "Elija al menos una respuesta para continuar.",
  "Choose an answer to continue.": "Elija una respuesta para continuar.",
  "Next question": "Siguiente pregunta",
  "Enter a number to continue.": "Escriba un número para continuar.",
  "Type an answer, or choose one of the suggestions.": "Escriba una respuesta, o elija una de las sugerencias.",
  "Enter just a number, for example 2.": "Escriba solo un número, por ejemplo 2.",
  "Section {n} of {total}": "Sección {n} de {total}",
  "Complete": "Completado",
  "Your answers have been sent to your care team.": "Sus respuestas se han enviado a su equipo de atención.",
  "Finish": "Terminar",
  ", your earlier answer": ", su respuesta anterior",

  // messages from the server
  "Something went wrong. Please try again.": "Algo salió mal. Por favor intente otra vez.",
  "Connection problem. Please try again.": "Problema de conexión. Por favor intente otra vez.",
  "Please say just one number.": "Por favor diga solo un número.",
  "Please select one of the options below.": "Por favor elija una de las opciones.",
  "Please choose just one option.": "Por favor elija solo una opción.",
  "Please type an answer before sending.": "Por favor escriba una respuesta antes de enviar.",
  "Please keep your answer under 500 characters.": "Por favor use menos de 500 caracteres.",
  "Please enter just a number.": "Por favor escriba solo un número.",
  "Please enter a number from {low} to {high}.": "Por favor escriba un número del {low} al {high}.",
  "“{choice}” can't be combined with other choices.": "“{choice}” no se puede combinar con otras opciones.",
  "Please enter your full name using letters.": "Por favor escriba su nombre completo con letras.",
  "That date doesn't exist. Please check your date of birth.": "Esa fecha no existe. Revise su fecha de nacimiento.",
  "Please check your date of birth.": "Por favor revise su fecha de nacimiento.",
  "This link isn't set up. Please tell a staff member.": "Este enlace no está configurado. Avise a un miembro del personal.",
  "This visit has expired. Please start again.": "Esta visita venció. Por favor comience de nuevo.",
  "That question was already answered.": "Esa pregunta ya fue contestada.",
  "We couldn't save your answers. Please try again, or tell a staff member.":
    "No pudimos guardar sus respuestas. Intente otra vez, o avise a un miembro del personal.",
};

/** `text` in the page's language, with {name} parts filled in. */
function t(text, values = {}) {
  const worded = LANG === "es" && text in SPANISH ? SPANISH[text] : text;
  return worded.replace(/\{(\w+)\}/g, (part, key) => (key in values ? values[key] : part));
}

/** The server words its messages in English; a few hold a number or a choice. */
function fromServer(message) {
  let found = message.match(/^Please enter a number from (\S+) to (\S+)\.$/);
  if (found) return t("Please enter a number from {low} to {high}.", { low: found[1], high: found[2] });
  found = message.match(/^“(.+)” can't be combined with other choices\.$/);
  if (found) return t("“{choice}” can't be combined with other choices.", { choice: found[1] });
  return t(message);
}

/** Spanish is compared without accents or the opening ¿ ¡: speech recognition is not consistent about them. */
const fold = (text) => (LANG === "es"
  ? text.normalize("NFD").replace(/\p{M}/gu, "").replace(/[¿¡]/g, "") : text);

/* What a patient may say about the conversation itself. */
const WORDS = {
  en: {
    // The patient is asking Mia something. She only asks the set questions.
    asking: /^(what|why|how|who|when|where|can|could|do|does|is|are)\b.*\?$|\b(what does (that|this|it) mean|what do you mean|i don'?t understand|i do not understand|can you explain)\b/i,
    // Every word has to belong to a yes (or a no), so "yes, but..." or a new answer is not taken for one.
    yes: /^(?=.*\b(yes|yeah|yep|yup|ya|yah|correct|right|sure|send|it is|that['’]?s it)\b)((yes|yeah|yep|yup|ya|yah|correct|right|sure|send|ok|okay|that['’]?s|that|it['’]?s|it|is|very|good|absolutely|please)\b\s*)+$/,
    no: /^(?=.*\b(no|nope|nah|not|wrong|incorrect|try again)\b)((no|nope|nah|not|wrong|incorrect|that['’]?s|that|it['’]?s|it|is|right|correct|try|again)\b\s*)+$/,
    repeat: /^((can you |could you )?(repeat|repeat that|repeat the question|say that again)|pardon)$/,
    back: /^(go back|previous question)$/,
  },
  es: {
    asking: /^(que|por que|como|quien|cuando|donde|cual|puede|puedo|es|son)\b.*\?$|\b(que significa|que quiere decir|no entiendo|no comprendo|puede explicar|me puede explicar)\b/i,
    yes: /^(?=.*\b(si|correcto|claro|exacto|asi es|eso es|esta bien|afirmativo|enviar)\b)((si|correcto|claro|exacto|asi|es|eso|esta|bien|muy|afirmativo|enviar|envielo|por favor|ok|okay)\b\s*)+$/,
    no: /^(?=.*\b(no|incorrecto|mal|otra vez|de nuevo)\b)((no|incorrecto|mal|esta|es|eso|asi|correcto|otra|vez|de|nuevo)\b\s*)+$/,
    repeat: /^((puede |podria )?(repetir|repita|repitalo|repetirlo|repetir la pregunta|otra vez)( por favor)?|como|que dijo)$/,
    back: /^(atras|regresar|regrese|volver|vuelva|pregunta anterior)$/,
  },
}[LANG];

/* The words already in the page. */
if (LANG === "es") {
  document.documentElement.lang = "es";
  document.title = t(document.title);
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const node = texts.currentNode, words = node.textContent.trim().replace(/\s+/g, " ");
    if (words in SPANISH) node.textContent = node.textContent.replace(node.textContent.trim(), SPANISH[words]);
  }
  for (const name of ["aria-label", "title"]) {
    document.querySelectorAll(`[${name}]`).forEach((node) => node.setAttribute(name, t(node.getAttribute(name))));
  }
}
