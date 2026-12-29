"""The Spanish (Puerto Rico) wording a patient sees and hears, and Mia's recorded Spanish voice.

Answers are still stored with their English labels, so scoring and the report are the same in both languages.
Every spoken sentence here has a recording and a clip made ahead of time (see mia-studio). Changing one means
making its recording and clip again: tests/test_spanish.py fails until then. A Puerto Rican Spanish speaker
should check the wording, and the health questionnaires should use their official Spanish versions.
"""
import json
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).parent / "static" / "mia" / "es"

MODULE_NAMES = {
    "About you": "Sobre usted",
    "Mood & wellbeing": "Estado de ánimo y bienestar",
    "Lifestyle habits": "Hábitos de vida",
    "Daily activities": "Actividades diarias",
    "Safety": "Seguridad",
    "History & care team": "Antecedentes y equipo de atención",
}

# Answer choices, by the English label they are stored as.
LABELS = {
    "No": "No",
    "Yes": "Sí",
    "Female": "Femenino",
    "Male": "Masculino",
    "Prefer not to say": "Prefiero no decirlo",
    "Yes, this is my first": "Sí, es la primera",
    "No, I've had one before": "No, ya he tenido una antes",
    "I'm not sure": "No estoy seguro",
    "Excellent": "Excelente",
    "Very Good": "Muy buena",
    "Good": "Buena",
    "Fair": "Regular",
    "Poor": "Mala",
    "Not at all": "Ningún día",
    "Several days": "Varios días",
    "More than half the days": "Más de la mitad de los días",
    "Nearly every day": "Casi todos los días",
    "Never": "Nunca",
    "Almost Never": "Casi nunca",
    "Sometimes": "A veces",
    "Fairly Often": "Bastante a menudo",
    "Very Often": "Muy a menudo",
    "Rarely or Never": "Rara vez o nunca",
    "Often": "A menudo",
    "Rarely lonely, and I have support": "Casi nunca siento soledad y tengo apoyo",
    "Sometimes lonely": "A veces siento soledad",
    "Often lonely, or no reliable support": "A menudo siento soledad, o no tengo apoyo confiable",
    "None": "Ninguno",
    "Mild": "Leve",
    "Moderate": "Moderado",
    "Severe": "Intenso",
    "Never used": "Nunca he usado",
    "Former user": "Usaba antes",
    "Current user": "Uso actualmente",
    "Monthly or less": "Una vez al mes o menos",
    "2–4 times a month": "De 2–4 veces al mes",
    "2–3 times a week": "De 2–3 veces a la semana",
    "4 or more times a week": "4 o más veces a la semana",
    "1–2": "1–2",
    "3–4": "3–4",
    "5–6": "5–6",
    "7–9": "7–9",
    "10+": "10+",
    "Less than monthly": "Menos de una vez al mes",
    "Monthly": "Una vez al mes",
    "Weekly": "Una vez a la semana",
    "Daily or almost daily": "A diario o casi a diario",
    "0 days": "0 días",
    "1–2 days": "1–2 días",
    "3–4 days": "3–4 días",
    "5 or more days": "5 o más días",
    "3+ servings, no food access issues": "3 o más porciones, sin problemas para conseguir alimentos",
    "1–2 servings": "1–2 porciones",
    "0 servings, or trouble getting healthy food": "0 porciones, o dificultad para conseguir alimentos saludables",
    "Seen dentist in past year, no issues": "Vi al dentista en el último año, sin problemas",
    "Over 12 months since last dental visit": "Hace más de 12 meses de mi última visita al dentista",
    "Active pain or trouble chewing": "Dolor actual o dificultad para masticar",
    "Not sexually active": "Sin actividad sexual",
    "Sexually active, no concerns": "Con actividad sexual, sin preocupaciones",
    "Sexually active with concerns or new partners": "Con actividad sexual y preocupaciones o parejas nuevas",
    "No, completely independent": "No, no necesito ninguna ayuda",
    "Yes, need help with one or more": "Sí, necesito ayuda con una o más",
    "Independent": "Sin ayuda",
    "Needs assistive device": "Necesito un aparato de apoyo",
    "Needs human help": "Necesito ayuda de una persona",
    "Needs some help": "Necesito algo de ayuda",
    "Unable to do": "No puedo hacerlo",
    "Yes, frequently": "Sí, con frecuencia",
    "Already wear hearing aids": "Ya uso audífonos",
    "None of these apply": "Ninguno de estos",
    "No working smoke or carbon monoxide detector": "No hay un detector de humo o de monóxido de carbono que funcione",
    "Loose rugs, poor lighting, or no grab bars in bathroom": "Alfombras sueltas, poca luz o falta de barras de apoyo en el baño",
    "I don't always wear a seat belt": "No siempre uso el cinturón de seguridad",
    "My medication list is accurate, no changes": "Mi lista de medicamentos es correcta, sin cambios",
    "I have changes or side effects to report": "Tengo cambios o efectos secundarios que informar",
    "No others": "Ningún otro",
    "Yes, occasionally": "Sí, de vez en cuando",
    "On file, no discussion needed": "Está registrado, no necesito hablarlo",
    "On file, want to review": "Está registrado, quiero revisarlo",
    "Not on file, want to discuss today": "No está registrado, quiero hablarlo hoy",
    "Not on file, decline discussion today": "No está registrado, prefiero no hablarlo hoy",
    "Within the last 15 years": "En los últimos 15 años",
    "More than 15 years ago": "Hace más de 15 años",
}

# Questions, and the questions asked when an answer leaves something out.
TEXT = {
    "What sex were you assigned at birth?": "¿Qué sexo le asignaron al nacer?",
    "Is this your first Medicare Annual Wellness Visit?": "¿Es esta su primera visita anual de bienestar de Medicare?",
    "In general, would you say your health is:": "En general, diría que su salud es:",
    "Over the last 2 weeks, how often have you been bothered by little interest or pleasure in doing things?": "En las últimas 2 semanas, ¿con qué frecuencia le ha molestado tener poco interés o placer en hacer cosas?",
    "Over the last 2 weeks, how often have you been bothered by feeling down, depressed, or hopeless?": "En las últimas 2 semanas, ¿con qué frecuencia le ha molestado sentirse decaído, deprimido o sin esperanzas?",
    "Over the last 2 weeks, how often have you been bothered by trouble falling or staying asleep, or sleeping too much?": "En las últimas 2 semanas, ¿con qué frecuencia le ha molestado tener dificultad para conciliar o mantener el sueño, o dormir demasiado?",
    "Over the last 2 weeks, how often have you been bothered by feeling tired or having little energy?": "En las últimas 2 semanas, ¿con qué frecuencia le ha molestado sentir cansancio o tener poca energía?",
    "Over the last 2 weeks, how often have you been bothered by poor appetite or overeating?": "En las últimas 2 semanas, ¿con qué frecuencia le ha molestado tener poco apetito o comer en exceso?",
    "Over the last 2 weeks, how often have you been bothered by feeling bad about yourself, or that you are a failure or have let yourself or your family down?": "En las últimas 2 semanas, ¿con qué frecuencia le ha molestado sentirse mal consigo, o sentir que es un fracaso o que ha quedado mal con usted o con su familia?",
    "Over the last 2 weeks, how often have you been bothered by trouble concentrating on things, such as reading or watching television?": "En las últimas 2 semanas, ¿con qué frecuencia le ha molestado tener dificultad para concentrarse en cosas, como leer o ver televisión?",
    "Over the last 2 weeks, how often have you been bothered by moving or speaking so slowly that others could notice, or being so restless that you move around much more than usual?": "En las últimas 2 semanas, ¿con qué frecuencia le ha molestado moverse o hablar tan despacio que otras personas pudieron notarlo, o sentir tanta inquietud que se mueve mucho más de lo normal?",
    "Over the last 2 weeks, how often have you been bothered by thoughts that you would be better off dead, or of hurting yourself in some way?": "En las últimas 2 semanas, ¿con qué frecuencia le ha molestado pensar que sería preferible morir, o pensar en hacerse daño de alguna manera?",
    "How often have you felt overwhelmed by stress or unable to control important things in your life over the past month?": "En el último mes, ¿con qué frecuencia ha sentido que el estrés le supera o que no puede controlar cosas importantes en su vida?",
    "How often do you feel irritable or have trouble controlling your temper?": "¿Con qué frecuencia siente irritabilidad o tiene dificultad para controlar su mal genio?",
    "How often do you feel lonely or isolated from those around you, and do you have someone you can rely on if you need help?": "¿Con qué frecuencia siente soledad o aislamiento de las personas que le rodean, y tiene alguien en quien confiar si necesita ayuda?",
    "Over the past week, have you had physical pain that interfered with your daily activities?": "En la última semana, ¿ha tenido dolor físico que afectara sus actividades diarias?",
    "Where is the pain located?": "¿Dónde siente el dolor?",
    "Have you had this pain for more than 3 months?": "¿Ha tenido este dolor por más de 3 meses?",
    "Over the past week, how would you rate your average level of fatigue or tiredness?": "En la última semana, ¿cómo calificaría su nivel promedio de fatiga o cansancio?",
    "Do you currently use any tobacco or nicotine products, including cigarettes, cigars, smokeless tobacco, or vapes?": "¿Actualmente usa algún producto de tabaco o nicotina, como cigarrillos, puros, tabaco sin humo o vapeadores?",
    "How many cigarettes or uses per day?": "¿Cuántos cigarrillos o usos al día?",
    "Are you interested in quitting in the next 30 days?": "¿Le interesa dejarlo en los próximos 30 días?",
    "About how many years did you smoke?": "¿Más o menos cuántos años fumó?",
    "On average, how many packs per day?": "En promedio, ¿cuántos paquetes al día?",
    "How often do you have a drink containing alcohol?": "¿Con qué frecuencia toma una bebida que contiene alcohol?",
    "On a typical day when you drink, how many standard drinks do you have?": "En un día típico en que bebe, ¿cuántas bebidas estándar toma?",
    "How often do you have 4 or more drinks on one occasion?": "¿Con qué frecuencia toma 4 o más bebidas en una sola ocasión?",
    "In the past year, have you used any recreational drugs, or used prescription medications (such as pain pills or sedatives) for non-medical reasons or in higher doses than prescribed?": "En el último año, ¿ha usado drogas recreativas, o medicamentos recetados (como analgésicos o sedantes) por razones no médicas o en dosis mayores que las recetadas?",
    "Which substances or medications, and how often?": "¿Qué sustancias o medicamentos, y con qué frecuencia?",
    "How many days per week do you do moderate-to-vigorous physical activity (like brisk walking) for at least 30 minutes?": "¿Cuántos días a la semana hace actividad física de moderada a intensa (como caminar a paso rápido) durante al menos 30 minutos?",
    "How many servings of fruits and vegetables do you eat on a typical day, and do you have trouble affording or accessing healthy food?": "¿Cuántas porciones de frutas y verduras come en un día típico, y tiene dificultad para pagar o conseguir alimentos saludables?",
    "Have you seen a dentist in the past 12 months, or do you have any tooth pain, bleeding gums, or trouble chewing?": "¿Ha visto a un dentista en los últimos 12 meses, o tiene dolor de dientes, sangrado de encías o dificultad para masticar?",
    "Are you sexually active, and do you have any concerns about sexual health, function, or sexually transmitted infections?": "¿Tiene actividad sexual, y tiene alguna preocupación sobre su salud sexual, su función sexual o infecciones de transmisión sexual?",
    "Do you need help from another person or special equipment with any of these: bathing, dressing, grooming, eating, using the toilet, or getting in and out of a bed or chair?": "¿Necesita ayuda de otra persona o equipo especial para alguna de estas cosas: bañarse, vestirse, arreglarse, comer, usar el baño, o acostarse y levantarse de la cama o de una silla?",
    "Bathing: how do you manage?": "Bañarse: ¿cómo se las arregla?",
    "Dressing: how do you manage?": "Vestirse: ¿cómo se las arregla?",
    "Grooming: how do you manage?": "Arreglarse: ¿cómo se las arregla?",
    "Feeding: how do you manage?": "Comer: ¿cómo se las arregla?",
    "Toileting: how do you manage?": "Usar el baño: ¿cómo se las arregla?",
    "Transferring / Ambulation: how do you manage?": "Trasladarse y caminar: ¿cómo se las arregla?",
    "Do you need help with any everyday tasks such as using the phone, preparing meals, housekeeping, laundry, transportation, grocery shopping, taking medications, or managing money?": "¿Necesita ayuda con alguna tarea diaria, como usar el teléfono, preparar comidas, limpiar la casa, lavar la ropa, transportarse, hacer las compras, tomar medicamentos o manejar el dinero?",
    "Using the telephone: how do you manage?": "Usar el teléfono: ¿cómo se las arregla?",
    "Preparing food: how do you manage?": "Preparar comida: ¿cómo se las arregla?",
    "Housekeeping: how do you manage?": "Limpiar la casa: ¿cómo se las arregla?",
    "Laundry: how do you manage?": "Lavar la ropa: ¿cómo se las arregla?",
    "Transportation: how do you manage?": "Transporte: ¿cómo se las arregla?",
    "Shopping: how do you manage?": "Hacer las compras: ¿cómo se las arregla?",
    "Taking medications: how do you manage?": "Tomar medicamentos: ¿cómo se las arregla?",
    "Managing finances: how do you manage?": "Manejar las finanzas: ¿cómo se las arregla?",
    "Have you fallen in the past 12 months?": "¿Se ha caído en los últimos 12 meses?",
    "How many times did you fall?": "¿Cuántas veces se cayó?",
    "Were you injured?": "¿Se lastimó?",
    "Do you feel unsteady when standing or walking?": "¿Siente inestabilidad al estar de pie o al caminar?",
    "Do you worry about falling?": "¿Le preocupa caerse?",
    "Do you have difficulty hearing the television, phone conversations, or people speaking in a noisy room?": "¿Tiene dificultad para oír la televisión, las llamadas telefónicas o a las personas que hablan en un lugar ruidoso?",
    "Please check any safety gaps that apply to you right now:": "Marque cualquier problema de seguridad que tenga ahora mismo:",
    "Do you currently drive a motor vehicle?": "¿Actualmente guía un vehículo de motor?",
    "Have you had any near-misses, trouble seeing road signs or glare at night, or family concerns about your driving?": "¿Ha tenido casi accidentes, problemas para ver las señales o deslumbramiento de noche, o preocupaciones de su familia sobre cómo guía?",
    "Have you ever been hospitalized, had surgery, or been diagnosed with major conditions like heart disease, diabetes, high blood pressure, stroke, COPD/asthma, or cancer?": "¿Alguna vez le han hospitalizado, operado o diagnosticado una enfermedad grave, como enfermedad del corazón, diabetes, presión alta, derrame cerebral, EPOC o asma, o cáncer?",
    "Please list the conditions or events.": "Por favor mencione las enfermedades o los eventos.",
    "Have your parents, brothers, sisters, or children had heart disease, stroke, diabetes, high blood pressure, or cancer?": "¿Sus padres, hermanos o hijos han tenido enfermedad del corazón, derrame cerebral, diabetes, presión alta o cáncer?",
    "Who was affected, and by what?": "¿Quién fue afectado, y por qué enfermedad?",
    "Are you taking all your prescribed medications as directed? And are you taking any over-the-counter drugs, vitamins, or herbal supplements your clinic may not know about?": "¿Está tomando todos sus medicamentos recetados según las indicaciones? ¿Y toma algún medicamento sin receta, vitaminas o suplementos de hierbas que su clínica quizás no conozca?",
    "Please describe what was added, stopped, or any side effects.": "Por favor describa lo que se agregó o se suspendió, o cualquier efecto secundario.",
    "Are you currently prescribed an opioid pain medicine, such as oxycodone, hydrocodone, tramadol, or morphine?": "¿Actualmente tiene receta para un analgésico opioide, como oxicodona, hidrocodona, tramadol o morfina?",
    "Are you still taking it as prescribed?": "¿Todavía lo toma según las indicaciones?",
    "Do you have Naloxone (Narcan) at home?": "¿Tiene Naloxona (Narcan) en casa?",
    "Aside from this clinic, do you see any specialists or behavioral health providers, or use medical equipment suppliers (like oxygen, CPAP, or walkers)?": "Aparte de esta clínica, ¿ve a algún especialista o profesional de salud mental, o usa proveedores de equipo médico (como oxígeno, CPAP o andadores)?",
    "Please list their names and specialties.": "Por favor mencione sus nombres y especialidades.",
    "Have you, or has anyone close to you, noticed any new trouble with your memory, word-finding, or confusion over the past year?": "¿Usted o alguien cercano ha notado algún problema nuevo de memoria, para encontrar las palabras, o confusión durante el último año?",
    "Do you have a living will or healthcare proxy on file, and would you like to discuss advance care planning with your provider today?": "¿Tiene registrado un testamento vital o un representante para decisiones médicas, y le gustaría hablar hoy con su médico sobre la planificación anticipada de su atención?",
    "How long ago did you quit?": "¿Cuánto tiempo hace que lo dejó?",
    "How often do you have 5 or more drinks on one occasion?": "¿Con qué frecuencia toma 5 o más bebidas en una sola ocasión?",
    "Since your last wellness visit, have you had any new diagnoses, hospitalizations, ER visits, or surgeries?": "Desde su última visita de bienestar, ¿ha tenido nuevos diagnósticos, hospitalizaciones, visitas a la sala de emergencias o cirugías?",
    "Have there been any new major health diagnoses in your immediate family since your last visit?": "¿Ha habido nuevos diagnósticos de salud importantes en su familia cercana desde su última visita?",
    "Which part of your body hurts?": "¿Qué parte del cuerpo le duele?",
    "About how many cigarettes or uses per day?": "¿Más o menos cuántos cigarrillos o usos al día?",
    "Which substance or medication?": "¿Qué sustancia o medicamento?",
    "How often do you use it?": "¿Con qué frecuencia lo usa?",
    "Which condition, surgery or hospital stay was it?": "¿Qué enfermedad, cirugía u hospitalización fue?",
    "Which family member was affected?": "¿Qué familiar fue afectado?",
    "What condition did they have?": "¿Qué enfermedad tuvo?",
    "Which medicine is this about?": "¿De qué medicamento se trata?",
    "What changed, or what side effect did you notice?": "¿Qué cambió, o qué efecto secundario notó?",
    "What is the provider's or supplier's name?": "¿Cómo se llama el profesional o proveedor?",
    "What is their specialty or service?": "¿Cuál es su especialidad o servicio?",
}

# Hints, placeholders and suggested answers.
OTHER = {
    "Select all that apply.": "Seleccione todas las que correspondan.",
    "Select an option or type your answer": "Elija una opción o escriba su respuesta",
    "Type your answer": "Escriba su respuesta",
    "Type a number…": "Escriba un número…",
    "e.g. Father: diabetes": "p. ej., Padre: diabetes",
    "e.g. Dr. Lee, cardiology": "p. ej., Dr. Rivera, cardiología",
    "Lower back": "Espalda baja",
    "Neck": "Cuello",
    "Knee": "Rodilla",
    "Hip": "Cadera",
    "Shoulder": "Hombro",
    "Head": "Cabeza",
    "1–5 a day": "1–5 al día",
    "6–10 a day": "6–10 al día",
    "11–20 a day": "11–20 al día",
    "More than 20 a day": "Más de 20 al día",
    "High blood pressure": "Presión alta",
    "Diabetes": "Diabetes",
    "Heart disease": "Enfermedad del corazón",
    "Asthma / COPD": "Asma / EPOC",
    "Surgery": "Cirugía",
    "Hospital stay": "Hospitalización",
}


def said(sentences_of_text):
    """Each English question or follow-up question in Spanish. Anything else is returned unchanged."""
    return TEXT.get(sentences_of_text) or OTHER.get(sentences_of_text) or sentences_of_text


def label(english):
    return LABELS.get(english, english)


def follow_up(asked):
    """Several follow-up questions joined into one."""
    for english, spanish in TEXT.items():
        asked = asked.replace(english, spanish)
    return asked


@lru_cache(maxsize=1)
def recordings():
    """{sentence: file} for every line recorded in Mia's Spanish voice. Empty if they aren't installed."""
    index = FOLDER / "voice.json"
    return json.loads(index.read_text(encoding="utf-8")) if index.exists() else {}


def recording(sentence):
    """That sentence as audio (AAC in mp4), or None: Spanish has no voice made on the spot."""
    name = recordings().get(sentence)
    return (FOLDER / "voice" / name).read_bytes() if name else None
