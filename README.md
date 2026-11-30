# feedback-rag-engine

Motor para crear **asistentes de preguntas y respuestas con RAG** (recuperación + generación) que **aprenden de las respuestas mejor calificadas**. El motor no sabe nada del dominio: cada asistente es una carpeta con su identidad, su base de conocimiento y su set de evaluación. Cambiar de hospital a tienda o a biblioteca es cambiar una variable.

**Stack:** Python · Django · ChromaDB · sentence-transformers · Ollama, APIs compatibles con OpenAI o con Anthropic · Bootstrap 5

> Nació como fork de [augustine-aj/Adlux-Connect](https://github.com/augustine-aj/Adlux-Connect) para la materia Programación IV. El original no instalaba y su RAG no devolvía contexto; este fork lo hace funcionar y lo convierte en un motor genérico.

## Cómo funciona

```
pregunta ──► embedding multilingüe ──► ChromaDB: las 3 entradas más parecidas
                                              │
respuesta + fuente ◄── LLM (Ollama local o una API remota) ◄── prompt con Context / Question
        │
        └── el usuario califica 1–4 ──► promover_faq: las respuestas con 3 o más entran a la base
```

1. **Recuperación semántica:** la pregunta se convierte en vector (`paraphrase-multilingual-mpnet-base-v2`) y se buscan las 3 entradas más cercanas en ChromaDB.
2. **Generación con contexto:** el LLM responde solo con esas entradas; si la información no está, lo dice. La entrada más cercana se muestra como fuente.
3. **Ciclo de feedback:** cada respuesta se califica del 1 al 4 y el admin las filtra por calificación. `manage.py promover_faq` suma las bien calificadas a la base, así el asistente cubre más preguntas con el uso.
4. **Evaluación:** cada asistente trae preguntas con la respuesta esperada (y algunas fuera de tema) para medir la búsqueda y el chat completo.

## Asistentes incluidos

| Asistente | Organización | Entradas | Preguntas de evaluación |
|---|---|---|---|
| `hsjd` · Juancito | Hospital San Juan de Dios (datos públicos curados a mano; no oficial) | 26 | 14 |
| `nexview` · Nexi | NexView Tecnología, tienda online (ficticia) | 20 | 10 |
| `biblioteca` · Lía | Biblioteca Municipal Los Álamos (ficticia) | 20 | 10 |

### Crear tu propio asistente

```
chatbot/assistants/mi-asistente/
├── assistant.json   {"name": "...", "organization": "...", "description": "...", "collection": "mi-asistente", "instructions": "..."}
├── faq.json         [{"id": "...", "question": "...", "answer": "..."}, ...]
└── eval.json        [{"question": "...", "expected": ["id de faq.json"]}, ...]   (expected vacío = fuera de tema)
```

Después: `ASSISTANT=mi-asistente manage.py indexar_faq` y arrancar el servidor con `ASSISTANT=mi-asistente`.

## Resultados medidos

`manage.py evaluar --recuperacion` sobre las 28 preguntas con respuesta conocida de los tres asistentes (en español, varias reformuladas a propósito):

| Modelo de embeddings | Correcta en 1er lugar | Correcta entre las 3 primeras |
|---|---|---|
| `all-mpnet-base-v2` (el del proyecto original, entrenado en inglés) | 21/28 (75 %) | 23/28 (82 %) |
| `paraphrase-multilingual-mpnet-base-v2` (actual) | **24/28 (86 %)** | **25/28 (89 %)** |

Por eso el LLM recibe las 3 primeras y no solo la mejor.

Chat completo (`manage.py evaluar`) con `nexview` y `gpt-oss-120b`: las 8 preguntas del dominio quedan respondidas con la información correcta, salvo una donde la búsqueda no encontró la entrada y el asistente respondió que no tenía esa información en lugar de inventar; las 2 fuera de tema se rechazan. Unos 2 s por respuesta.

## Configuración

| Variable | Para qué | Por defecto |
|---|---|---|
| `ASSISTANT` | Asistente activo (carpeta en `chatbot/assistants/`) | `hsjd` |
| `LLM_PROVIDER` | `ollama` (local), `openai` (API compatible con OpenAI: OpenRouter, Groq, LM Studio…) o `anthropic` (API compatible con Anthropic Messages, incluido un proxy local que agrupa proveedores) | `ollama` |
| `LLM_MODEL` | Modelo a usar | `llama3.2` con Ollama; obligatorio con `openai` y `anthropic` |
| `OLLAMA_BASE_URL` | Servidor de Ollama (puede ser otra máquina con GPU) | `http://localhost:11434` |
| `LLM_BASE_URL` | URL base de la API: con `openai` incluye `/v1` (p. ej. `https://api.groq.com/openai/v1`); con `anthropic`, sin `/v1` (p. ej. `http://localhost:8082`) | — |
| `LLM_API_KEY` | Clave de esa API, si la pide | — |
| `EMBEDDING_MODEL` | Modelo de embeddings (si lo cambiás, volvé a indexar) | `paraphrase-multilingual-mpnet-base-v2` |
| `RAG_TOP_K` | Entradas que recibe el LLM como contexto | `3` |

## Instalación y ejecución

### Requisitos

- Python 3.11 con `venv`
- Un LLM: Ollama con `llama3.2` (ideal con GPU NVIDIA) o una API compatible con OpenAI
- ~2 GB libres para el venv; el modelo de embeddings (~1 GB) se descarga solo la primera vez

### Puesta en marcha

```bash
git clone https://github.com/mattiasribera/feedback-rag-engine.git
cd feedback-rag-engine
python3.11 -m venv venv
./venv/bin/pip install -r requirements.txt
cd chatbot
../venv/bin/python manage.py migrate
../venv/bin/python manage.py compilemessages   # traducciones ES/EN
../venv/bin/python manage.py createsuperuser
ASSISTANT=nexview ../venv/bin/python manage.py indexar_faq

# con Ollama local
ASSISTANT=nexview ../venv/bin/python manage.py runserver
# o con una API remota (ejemplo: proxy local compatible con Anthropic)
ASSISTANT=nexview LLM_PROVIDER=anthropic LLM_BASE_URL=http://localhost:8082 LLM_MODEL=cerebras/gpt-oss-120b \
  ../venv/bin/python manage.py runserver
```

- App: http://localhost:8000/ (login) → `/chat/` → `/admin/`
- Medir la búsqueda: `ASSISTANT=nexview ../venv/bin/python manage.py evaluar --recuperacion`
- Medir el chat completo (latencia, fuente, respuesta): `ASSISTANT=nexview ../venv/bin/python manage.py evaluar`
- Sumar respuestas bien calificadas a la base: `../venv/bin/python manage.py promover_faq`
- Tests: `../venv/bin/python manage.py test chat`

## Lo que se hizo sobre el proyecto original

**Hacerlo funcionar:** RAG reparado (el embedding no se convertía a lista y Chroma nunca devolvía contexto), `requirements.txt` instalable, migraciones rotas consolidadas, sin bases ni binarios versionados.

**Motor genérico:** asistentes como carpetas de configuración, proveedor de LLM intercambiable, embeddings multilingües con top-3 de contexto y error claro (503) cuando el LLM no responde.

**Seguridad:** `SECRET_KEY`, `DEBUG` y `ALLOWED_HOSTS` por entorno; el login ya no escribe credenciales en el log.

**Calidad:** calificación 1–4, filtros en el admin, promoción a la base, evaluación de búsqueda y de chat, tests automatizados.

**Interfaz:** Bootstrap 5.3 local, chat responsive, modo claro/oscuro, español por defecto con selector ES/EN.

## Créditos y licencia

Proyecto original de [augustine-aj](https://github.com/augustine-aj/Adlux-Connect), bajo licencia MIT; este fork mantiene la misma [licencia](LICENSE).

<details>
<summary>README original (en inglés)</summary>

# Adlux-Connect

## Work in Progress

**This project is currently under development. We're continuously enhancing and refining the Apollo Adlux Hospital RAG Chatbot system to deliver even more accurate, helpful, and seamless user experiences. Stay tuned for future updates!**


The Apollo Adlux Hospital RAG Chatbot system, Built with the Ollama 3.2 LLM model, this chatbot leverages Retrieval-Augmented Generation (RAG) to offer accurate, contextually relevant answers by pulling information from hospital resources and FAQs.

## Introduction

This project provides a transformative solution to healthcare systems by deploying a hospital-based chatbot that utilizes cutting-edge advancements in Artificial Intelligence (AI). By integrating the Retrieval-Augmented Generation (RAG) approach and leveraging powerful local generative AI models such as Llama 3.2, this application delivers fast, accurate, and secure responses, offering a personalized user experience for patients and medical staff alike.

The chatbot is equipped with advanced features like ChromaDB, a vector database for efficient data retrieval, and offers reliable AI-driven responses in a secure, local deployment. It helps bridge the gap in communication by offering easy access to health-related information, medical advice, appointment booking, and other essential services, ensuring users can receive the support they need promptly, without having to wait for human intervention.

## Key Benefits

- **Personalized Assistance:** The chatbot offers tailored responses based on a comprehensive health database containing information on health conditions, symptoms, treatment options, healthcare services, and more. This personalization ensures that each user receives relevant and precise advice.

- **24/7 Availability:** With round-the-clock availability, the chatbot offers instant access to information at any time, reducing patient wait times and improving the overall experience by providing immediate support, no matter the hour.

- **Improved Efficiency for Hospital Staff:** By automating frequent inquiries, appointment scheduling, and delivering general medical information, the chatbot reduces the administrative burden on hospital staff, allowing them to focus on more complex tasks and patient care.

- **Data Security and Compliance:** The AI model, which runs locally, ensures the confidentiality and security of patient data, remaining within the hospital’s secure network and adhering to stringent data protection and privacy regulations.

- **Scalability and Flexibility:** This system is designed to be easily integrable into any hospital environment, regardless of its size. It’s scalable to accommodate future growth and to adapt to the evolving needs of healthcare providers and their patients.
## Features

- **Advanced Chatbot Interaction:** Integrated with Llama 3.2, a state-of-the-art generative model, providing real-time, interactive communication between the system and users.
- **Efficient Data Retrieval:** Uses ChromaDB, a vector database that allows the system to fetch and deliver the most relevant information quickly, enhancing response quality and accuracy.
- **Tailored User Experience:** Personalized interactions designed to cater to specific healthcare inquiries ranging from basic queries to complex medical advice.
- **User Authentication**: Using custom user models (CustomUser) for user management.
- **Chat Session Management**: Chat history with unique session identifiers for seamless interaction tracking.
- **Persistent Data Storage**: Stores user inputs, chatbot responses, and user feedback for long-term reference.
- **Feedback System**: Allows users to rate the chatbot's responses (e.g., Bad, Average, Good, Excellent).
- **Timestamp Handling**: Records session start and end times.
- **Session Title Management**: Dynamically generates and updates session titles.
- **RAG Chatbot Integration**: Retrieval-augmented generation (RAG) using ChromaDB as a vector database.
- **Generative Model**: Llama 3.2, capable of functioning on a local machine, processes requests and generates appropriate responses.
  
## Real-World Example: Hospital-based Chatbot with RAG Approach

This chatbot aims to assist patients by providing real-time responses related to hospital services, medical conditions, available treatments, and doctor appointments. The RAG approach is implemented by storing relevant hospital data (e.g., medical conditions, doctor information, services) as embeddings in ChromaDB. When the user asks a question, the chatbot performs a retrieval task from the vector database and generates a contextual response using the Llama 3.2 model. This setup allows the bot to offer accurate and personalized medical responses, while also keeping healthcare data secure and localized for offline operation.

### How It Works:

1. **Vector Database with ChromaDB**: All important documents and data, including hospital policies, treatments, staff details, patient records, and frequently asked questions, are indexed and stored as vector embeddings in ChromaDB.
2. **RAG Architecture**: When a patient queries the chatbot about symptoms, treatments, or appointment availability, the model searches for relevant vectors in the database (retrieval) and combines them with generative responses based on pre-trained Llama 3.2 outputs to provide a comprehensive and dynamic answer.
3. **Local Deployment**: Since Llama 3.2 runs on a local machine, this system allows sensitive data such as medical information to be kept securely within hospital premises, reducing privacy concerns.

---

## Requirements

### Backend
- **Python 3.9 or above**
- **Django 4.0 or above**
- **PostgreSQL or SQLite** (or any Django-supported database)
- **ChromaDB** (for vector storage)
- **Llama 3.2** (Local Generative Model)

### Frontend
- **HTML, CSS** (Optionally using Django templates for customization)

</details>
