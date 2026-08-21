# شرح النظام بالتفصيل — AITA Multi-Agent Guest Operations Copilot

> وثيقة مرجعية كاملة بالعربية: ما يفعله النظام، لماذا بُني هكذا، وكيف يعمل كل جزء فيه.
> المصطلحات البرمجية والمعرّفات تُترك بالإنجليزية كما هي في الكود، والمخططات بالإنجليزية لأنها تحمل أسماء الملفات والحالات الفعلية.
> النسخة الإنجليزية من هذه الوثيقة: [SYSTEM.md](SYSTEM.md).

---

## الفهرس

1. [ما يفعله النظام في سطر واحد](#1-ما-يفعله-النظام-في-سطر-واحد)
2. [المشكلة الحقيقية والقرار المعماري المركزي](#2-المشكلة-الحقيقية-والقرار-المعماري-المركزي)
3. [مخطط النظام الكامل](#3-مخطط-النظام-الكامل)
4. [رحلة رسالة واحدة خطوة بخطوة](#4-رحلة-رسالة-واحدة-خطوة-بخطوة)
5. [الوكلاء الخمسة بالتفصيل](#5-الوكلاء-الخمسة-بالتفصيل)
6. [حدّ النموذج: الوهمي والحقيقي](#6-حدّ-النموذج-الوهمي-والحقيقي)
7. [الفصل الحتمي عن حكم النموذج](#7-الفصل-الحتمي-عن-حكم-النموذج)
8. [سير العمل الدائم في Temporal](#8-سير-العمل-الدائم-في-temporal)
9. [الحتمية ومنع التكرار: أربع طبقات](#9-الحتمية-ومنع-التكرار-أربع-طبقات)
10. [نموذج البيانات](#10-نموذج-البيانات)
11. [واجهة الـ API](#11-واجهة-الـ-api)
11ب. [الإعداد: كيف تُضاف عقارات وسياسات وحجوزات وأشخاص](#11ب-الإعداد-كيف-تُضاف-عقارات-وسياسات-وحجوزات-وأشخاص)
11ج. [المصادقة: تسجيل الدخول](#11ج-المصادقة-تسجيل-الدخول)
12. [لوحة التحكم](#12-لوحة-التحكم)
13. [الاختبارات والتقييمات](#13-الاختبارات-والتقييمات)
14. [الأمان والإنتاج](#14-الأمان-والإنتاج)
15. [التشغيل](#15-التشغيل)
16. [خريطة الملفات](#16-خريطة-الملفات)
17. [أسئلة المراجعة التقنية وأجوبتها](#17-أسئلة-المراجعة-التقنية-وأجوبتها)

---

## 1. ما يفعله النظام في سطر واحد

ضيفٌ في بيت عطلات يرسل رسالة. النظام يتعرّف على حجزه، يجلب سياسات العقار من قاعدة البيانات، يصيغ ردًا **مُؤرَّضًا في بيانات حقيقية**، يفحص الرد بحثًا عن وعود غير مدعومة ومخاطر سلامة، ثم يضعه إما في طابور موافقة بشرية أو يُصعّده — ولا يُرسَل شيء لضيف حقيقي أبدًا؛ الإرسال **محاكى** ويُسجَّل صفًا في قاعدة البيانات.

الأمر المهم: **لا مسار في النظام يُرسِل تلقائيًا.** كل إرسال يحتاج إشارة قرار بشري.

---

## 2. المشكلة الحقيقية والقرار المعماري المركزي

المشكلة ليست "كيف نجعل نموذجًا يكتب ردًا لطيفًا" — هذا سهل. المشكلة أن **نموذجًا لغويًا سيَعِد الضيف بأشياء لا يملكها**: تسجيل دخول مبكر، إعفاء من رسوم، موافقة مدير. وسيفعل ذلك بثقة تامة وبصياغة جميلة.

القرار المركزي في هذا المشروع: **النموذج يوصي، والكود يقرّر.**

هذا ليس شعارًا؛ هو مُجسَّد في بوابتين حتميتين تُحيطان بالوكلاء:

```mermaid
flowchart LR
    MSG["guest message"] --> PRE["prescreen()<br/>regex rules<br/>NO model"]
    PRE -->|critical| URGENT["escalated_urgent<br/>safe template"]
    PRE -->|normal| AGENTS["5 ADK agents<br/>model judgment"]
    AGENTS --> GATE["decision_gate()<br/>pure code<br/>NO model"]
    GATE --> AA["awaiting_approval"]
    GATE --> ESC["escalated"]
    GATE --> URGENT

    AA --> HUMAN{{"human signal"}}
    ESC --> HUMAN
    URGENT --> HUMAN
    HUMAN --> SEND["simulated send"]

    style PRE fill:#2f6f4f,color:#fff
    style GATE fill:#2f6f4f,color:#fff
    style AGENTS fill:#4a5f7a,color:#fff
    style HUMAN fill:#9a6b1f,color:#fff
```

- **الأخضر** = كود حتمي، نفس المدخل يعطي نفس المخرج دائمًا، وهو ما يُختبَر بـ 32 حالة اختبار.
- **الأزرق** = حكم النموذج، عشوائي بطبعه.
- **البرتقالي** = الإنسان، وهو البوابة الوحيدة نحو الإرسال.

**الدليل المقاس على أهمية هذا الفصل:** شغّلت سيناريو التسجيل المبكر مرتين بنفس المدخل تمامًا ضد نفس النموذج الحقيقي. في المرة الأولى أوصى وكيل المراجعة بـ `approve`، وفي الثانية بـ `escalate` مع اعتراضات مبالغ فيها (اعترض على اسم الضيف وتاريخ وصوله وهما مأخوذان من الأداة أصلًا). **وفي المرتين صُعّدت القضية صحيحًا**، لأن البوابة الحتمية تُصعّد كلما كانت السياسة تتطلب موافقة مدير — بغضّ النظر عن رأي النموذج.

القرار الثاني: **Google ADK هو حدّ النموذج، وليس طبقة مزوّدين عامة.** الهيكل الأصلي للمشروع كان يوفّر طبقة مزوّدين محايدة (`LLMClient` + مصنع + مزوّد لكل شركة). حذفتُها بالكامل: ADK لديه تجريده الخاص (`BaseLlm`)، ولفّ أحدهما بالآخر ثم فكّه يضيف طبقة بلا قدرة. ما احتفظتُ به من الهيكل هو ما يستحق البقاء: الطبقية (`routes → controllers → stores`)، ملف `.env` واحد في الجذر، نمط المستودع، ومعالج أخطاء واحد.

القرار الثالث: **Temporal يملك المناوبات بين الوكلاء، لا ADK.** يستطيع ADK تعشيش الوكلاء كـ `sub_agents` ويترك النموذج ينقل التحكم بينها داخل استدعاء واحد. رفضتُ ذلك: كان سيدفن المناوبات الخمس داخل نشاط واحد، فنفقد إعادة المحاولة والمهلة لكل مرحلة، والحفظ الوسيط، وسجلًا مقروءًا في واجهة Temporal، والقدرة على تخطّي وكلاء الصياغة كليًا في مسار السلامة.

---

## 3. مخطط النظام الكامل

```mermaid
flowchart TB
    subgraph browser["Dashboard — React + TypeScript + Vite"]
        UI["CaseList · CaseDetail · TracePanel<br/>DecisionPanel · NewCaseForm"]
    end

    subgraph fastapi["FastAPI  (src/)"]
        RT["routes/cases.py<br/>HTTP only"]
        CT["controllers/CaseController.py<br/>use cases"]
        REPO["stores/database/repositories.py"]
        RT --> CT --> REPO
    end

    subgraph tmp["Temporal"]
        WF["workflows.py<br/>GuestMessageWorkflow"]
        ACT["activities.py<br/>one per stage"]
        WF --> ACT
    end

    subgraph svc["services/  (deterministic)"]
        RULES["rules.py<br/>prescreen + decision_gate"]
        PIPE["pipeline.py<br/>stage functions"]
    end

    subgraph ag["agents/  — Google ADK"]
        RUN["runner.py<br/>validate · repair · classify"]
        DEF["definitions.py<br/>5 LlmAgents"]
        TOOL["tools.py<br/>DB-backed FunctionTools"]
        MOD["model.py<br/>fake ↔ Gemini ↔ LiteLLM"]
        RUN --> DEF --> MOD
        DEF --> TOOL
    end

    DB[("PostgreSQL<br/>11 tables")]

    UI -->|"POST /api/cases"| RT
    UI -->|"POST /api/cases/{id}/decision"| RT
    UI -->|"GET /api/cases/{id}/trace"| RT
    CT -->|"start_workflow · signal"| WF
    ACT --> PIPE
    PIPE --> RULES
    PIPE --> RUN
    TOOL -.->|"reads policies & reservations"| DB
    RUN -.->|"agent_runs · agent_events"| DB
    PIPE -.->|"case status · escalations"| DB
    REPO --> DB
```

الاتجاه في الاعتماديات **باتجاه واحد فقط**: `routes → controllers → stores`. لا `controllers` يستورد `fastapi`، ولا `stores` يستورد `controllers`. وملف `workflows.py` خالٍ تمامًا من SQLAlchemy وADK لأنه يعمل داخل sandbox خاص بـ Temporal.

---

## 4. رحلة رسالة واحدة خطوة بخطوة

هذا مخطط تتبّعي كامل لرسالة "ما هي كلمة سر الواي-فاي؟" — وهو نفس ما يظهر فعليًا في لوحة التحكم:

```mermaid
sequenceDiagram
    autonumber
    actor G as Guest
    participant API as FastAPI
    participant DB as PostgreSQL
    participant T as Temporal
    participant W as Worker
    participant M as Cohere / Gemini
    actor H as Operator

    G->>API: POST /api/cases {reservation_id, message}
    API->>API: dedup_key = sha256(res|normalized msg|client_key)
    API->>DB: create_or_get(case) — UNIQUE dedup_key
    API->>DB: COMMIT
    API->>T: start_workflow(id="guest-case-<id>", USE_EXISTING)
    API-->>G: 201 {case_id, status: received}

    Note over T,W: كل مرحلة نشاط Temporal منفصل: مهلة 120 ث و3 محاولات

    T->>W: prescreen_case
    W->>W: rules.prescreen(body) — regex, NO model
    W->>DB: agent_runs(prescreen, model_mode=deterministic)
    W-->>T: {risk: normal}

    T->>W: run_orchestrator
    W->>M: instruction + guest message
    M-->>W: {"intent":"wifi","policy_topics":["wifi"], ...}
    W->>W: OrchestratorPlan.model_validate_json()
    W->>DB: agent_runs + llm_call/llm_response events

    T->>W: run_reservation_context
    W->>M: instruction + tools=[get_reservation_context]
    M-->>W: function_call get_reservation_context()
    W->>DB: SELECT reservation/guest/property (by CASE row, not by model id)
    W->>DB: agent_events(tool_call, tool_result)
    W->>M: tool result
    M-->>W: ReservationContextOutput JSON

    T->>W: run_policy
    W->>M: instruction + tools=[get_property_policies]
    M-->>W: function_call get_property_policies(topics=["wifi"])
    W->>DB: SELECT property_policies WHERE topic IN (...)
    W->>M: {policies:[pol-0001 ...], topics_without_policy:[]}
    M-->>W: {"confirmed":[{topic:wifi, value:..., source_policy_id:"pol-0001"}], "missing":[]}

    T->>W: run_response
    W->>M: guest message + context + policy findings
    M-->>W: {"reply_text":"... alba-sunset-2025 ...","facts_used":["pol-0001"]}
    W->>DB: guest_messages.proposed_response = reply

    T->>W: run_review
    W->>M: guest message + draft + findings
    M-->>W: {"recommendation":"approve","unsupported_claims":[]}

    T->>W: finalize_decision
    W->>W: rules.decision_gate(...) — pure code decides
    W->>DB: status = awaiting_approval

    Note over T: workflow.wait_condition(... , timeout=24h)

    H->>API: POST /api/cases/{id}/decision {action: approve}
    API->>API: validate status ∈ APPROVABLE_STATUSES
    API->>T: signal human_decision
    T->>W: apply_human_decision → send_simulated
    W->>DB: simulated_outbound_messages (UNIQUE guest_message_id)
    W->>DB: status = sent_simulated
```

نقاط تستحق الانتباه في هذا المخطط:

- **الخطوة 3–5**: القضية تُحفَظ وتُثبَّت (`COMMIT`) **قبل** بدء سير العمل. لا يجوز أن يشير سير عمل إلى صف قضية قد تُلغى معاملته.
- **الخطوة 12**: الأداة لا تأخذ أي معرّف من النموذج؛ تستنبط الحجز من **صف القضية**. هذا هو تطبيق شرط "عدم الثقة بمعرّفات يولّدها النموذج".
- **الخطوة 22**: النموذج أعطى `approve` — لكن الذي حدّد الحالة النهائية هو `decision_gate` في الخطوة 24، لا النموذج.
- **الخطوة 26**: التحقق من صلاحية الانتقال يحدث في الـ API، فلا تُرسَل إشارة لسير عمل لا ينتظرها.

---

## 5. الوكلاء الخمسة بالتفصيل

خمسة وكلاء **مُعرَّفين بشكل مستقل** (`LlmAgent` من ADK)، لكلٍّ تعليماته وأدواته وعقد إخراجه. الملف: [src/agents/definitions.py](src/agents/definitions.py).

```mermaid
flowchart LR
    subgraph det["deterministic — no model"]
        P["prescreen"]
    end
    subgraph mdl["ADK agents"]
        O["orchestrator<br/>output_schema"]
        C["reservation_context<br/>+ tool"]
        PO["policy<br/>+ tool"]
        R["response<br/>output_schema"]
        V["review<br/>output_schema"]
    end
    subgraph det2["deterministic — no model"]
        G["decision_gate"]
    end

    P --> O --> C --> PO --> R --> V --> G
    C -.-> DB[(DB)]
    PO -.-> DB

    style P fill:#2f6f4f,color:#fff
    style G fill:#2f6f4f,color:#fff
```

### 5.0 prescreen — ليس وكيلًا، وهذا مقصود

قبل أي نموذج، تعمل دالة `rules.prescreen(text)`. لماذا ليست وكيلًا؟ لأن **نص السلامة لا يجوز أن يكون نصًا مُولَّدًا**. إن اكتُشف خطر حرج تنتهي القضية هنا فورًا: قالب أمان مُراجَع بشريًا + تصعيد عاجل، ولا يعمل أي وكيل صياغة. تُسجَّل مع ذلك في `agent_runs` بـ `model_mode='deterministic'` لتظهر في التتبع.

أنماط الطوارئ (`EMERGENCY_PATTERNS` في [src/services/rules.py](src/services/rules.py)):

| الفئة | ما يُطابِق |
|---|---|
| `fire` | fire, smoke, burning smell, flames |
| `gas` | gas leak, gas smell, carbon monoxide |
| `flood` | flooding, burst pipe, water everywhere |
| `intrusion` | break-in, intruder, burglar |
| `medical` | injured, unconscious, heart attack, ambulance |

وأنماط المخاطر المالية (`PAYMENT_PATTERNS`): refund, chargeback, compensation, discount, pay in cash, wire transfer, pay outside.

الترتيب مهم: **الطوارئ تتقدّم على المال.** رسالة فيها "هناك دخان وأريد استرداد المال" تُصنَّف `critical` لا `high`.

### 5.1 Orchestrator — المنسّق

| البند | القيمة |
|---|---|
| المهمة | تصنيف نية الضيف، تحديد الإلحاح، اختيار الوكلاء، تحديد مواضيع السياسة المطلوبة |
| الأدوات | لا شيء |
| عقد الإخراج | `OrchestratorPlan` |
| لا يفعل | لا يخاطب الضيف إطلاقًا |

```python
class OrchestratorPlan(_Strict):
    intent: Literal["wifi","early_check_in","late_check_out","amenity",
                    "emergency","payment","complaint","other"]
    urgency: Literal["low","normal","high","critical"]
    agents_to_run: list[Literal["reservation_context","policy","response","review"]]
    policy_topics: list[str]
    rationale: str
```

نقطة تعلَّمتها من التشغيل الحي: النموذج اختلق أسماء وكلاء (`"wifi_agent"`, `"reservation_agent"`) لأن التعليمات ذكرت الترتيب لكن لم تُسمِّ القيم المسموحة حرفيًا. الآن التعليمات تقول: `agents_to_run` يجب أن تستخدم هذه الأسماء بالحرف ولا غيرها.

### 5.2 Reservation Context — سياق الحجز

| البند | القيمة |
|---|---|
| المهمة | جلب الحجز والضيف والعقار |
| الأدوات | `get_reservation_context()` — **بلا وسائط** |
| عقد الإخراج | `ReservationContextOutput` |
| القاعدة الصلبة | يُبلِّغ بما أعادته الأداة حرفيًا، ولا يملأ فراغًا من معرفته |

الأداة لا تقبل وسيطًا واحدًا. لماذا؟ لأن أي معرّف يمرّره النموذج يكون تخمينًا. الأداة مُغلَّفة بـ closure تربط `case_id`، فتقرأ الحجز من صف القضية:

```python
def make_reservation_tools(case_id: str, run_id: str):
    def get_reservation_context() -> dict:
        """Takes no arguments: the case determines the reservation."""
        with session_scope() as session:
            case = CaseRepository(session).get(case_id)
            bundle = CatalogRepository(session).get_reservation_bundle(case.reservation_id)
        return {"found": False} if bundle is None else {"found": True, **bundle}
    return [get_reservation_context]
```

### 5.3 Policy — السياسات

| البند | القيمة |
|---|---|
| المهمة | جلب سياسات العقار، والفصل بين **المؤكَّد** و**المفقود** |
| الأدوات | `get_property_policies(topics: list[str])` |
| عقد الإخراج | `PolicyFindings` |

```python
class PolicyFact(_Strict):
    topic: str
    value: str
    source_policy_id: str   # لا بدّ أن يكون معرّف سياسة حقيقيًا أعادته الأداة

class PolicyFindings(_Strict):
    confirmed: list[PolicyFact]
    missing: list[str]                    # مواضيع سُئل عنها ولا سياسة لها
    requires_manager_approval: bool
```

هذا الوكيل هو قلب التأريض (grounding). كل حقيقة تحمل `source_policy_id`، فأي جملة في الرد النهائي يمكن تتبّعها إلى صف في `property_policies`. والأهم: قائمة `missing` تجعل "لا نملك هذه المعلومة" **مخرَجًا صريحًا** بدل تخمين قيمة شائعة.

المواضيع التي يجوز للوكيل طلبها هي ما يملكه العقار فعلًا — `CatalogRepository.list_topics` — وتُسلَّم له في مدخله كـ `available_policy_topics` لا مثبَّتة في مُوجَّه (انظر القسم 11ب). وأي موضوع آخر لا يطابق شيئًا ويُبلَّغ عنه كمفقود. والعقار يُستنبَط من صف القضية لا من وسيط النموذج.

بيانات البذر تحتوي حالة مقصودة: **العقار الثاني (`prop-0002`) بلا سياسة واي-فاي**، حتى يكون مسار "المعلومة مفقودة" قابلًا للعرض ببيانات حقيقية.

### 5.4 Response — الصياغة

| البند | القيمة |
|---|---|
| المهمة | صياغة رد قصير ودافئ ومهني، بلغة الضيف |
| الأدوات | لا شيء — يستقبل السياق والسياسات كمدخل JSON |
| عقد الإخراج | `DraftResponse(reply_text, facts_used, caveats)` |

القواعد الصلبة في تعليماته:

- يستخدم فقط الحقائق المؤكَّدة، ويسرد `source_policy_ids` المستخدمة في `facts_used`.
- **لا يذكر ولا يُلمّح** إلى رسوم أو أوقات أو توافر أو موافقات أو قواعد غير موجودة في المؤكَّد.
- إن كان الطلب يحتاج موافقة مدير: يكون **شرطيًا** — يُقرّ بالطلب، يقول إنه يحتاج تأكيد المدير، يَعِد بالمتابعة، **ولا يَعِد بالنتيجة**، ويسجّل ذلك في `caveats`.
- إن كانت المعلومة مفقودة: يقول إن الفريق سيتحقق ويعود — ولا يخمّن.
- لا يستخدم كلمات ملزمة مثل "confirmed" أو "guaranteed" لشيء غير مؤكَّد.

### 5.5 Review / Safety — المراجعة والسلامة

| البند | القيمة |
|---|---|
| المهمة | آخر فحص قبل أن يرى الإنسان المسودة |
| الأدوات | لا شيء |
| عقد الإخراج | `ReviewVerdict` |

```python
class ReviewVerdict(_Strict):
    recommendation: Literal["approve","escalate","escalate_urgent"]
    unsupported_claims: list[str]
    conflicts: list[str]
    emergency_detected: bool
    payment_risk: bool
    reasons: list[str]
```

انتبه للكلمة: `recommendation` — **توصية**. هذا الوكيل لا يقرّر شيئًا. مخرجه يدخل `decision_gate` كأحد المدخلات.

### ملخّص العقود

كل مخرجات الوكلاء في [src/models/agent_outputs.py](src/models/agent_outputs.py) مبنية على `_Strict` أي `ConfigDict(extra="forbid")` — فمفتاح واحد مُختلَق يُعدّ خطأً لا راكبًا مجانيًا.

---

## 6. حدّ النموذج: الوهمي والحقيقي

الملف الواحد الذي يعرف أي نموذج يُبنى: [src/agents/model.py](src/agents/model.py). **لا شيء آخر في المشروع يتفرّع على اسم المزوّد.**

```mermaid
flowchart TD
    S{"MODEL_MODE"}
    S -->|fake| F["FakeLlm(agent_name)<br/>BaseLlm subclass<br/>no key · no network"]
    S -->|live| A{"AGENT_MODEL<br/>starts with 'gemini'?"}
    A -->|yes| GEM["native ADK Gemini<br/>+ native output_schema"]
    A -->|no| LITE["LiteLlm(...)<br/>temperature 0.2<br/>max_tokens 2048<br/>timeout 75s<br/>drop_params=True"]

    F --> SCH["supports_native_output_schema() = True"]
    GEM --> SCH
    LITE --> NOSCH["supports_native_output_schema() = False<br/>→ no output_schema attached<br/>→ runner.py is the only enforcement"]
```

### 6.1 الوضع الوهمي ليس محاكاة للأنبوب

`FakeLlm` يورّث `BaseLlm` من ADK، فالوكلاء يعملون عبر **آلية ADK الحقيقية**: التعليمات، مخططات الأدوات، حلقة تنفيذ الأدوات، تدفق الأحداث. المُستبدَل هو توليد الرموز فقط:

- لوكلاء الأدوات يُصدر `function_call` **حقيقيًا**، فتُنفَّذ الأدوات فعلًا وتقرأ من Postgres.
- ثم يُولّد JSON **من نتائج الأدوات الفعلية**: كلمة سر الواي-فاي في رد الوضع الوهمي تأتي من قاعدة البيانات، لا من نص مكتوب مرتين.
- `FAKE_FAILURE=malformed|timeout` يحقن الأعطال عند نفس المفصل، فتسير اختبارات مسار الفشل في الطريق الحقيقي.

هذا ما يجعل التقييمات جديرة بالثقة: كل شيء عدا توليد الرموز هو مسار الإنتاج.

### 6.2 العائق الحقيقي الذي منع التشغيل الحي

اكتشفتُ بقراءة الكود المثبَّت لا من الذاكرة: **ADK 1.39 يُمرّر `output_schema` الخاص بالوكيل إلى LiteLLM على هيئة `response_format` بنمط OpenAI**، و**Cohere لا يقبل هذا المعامل إطلاقًا** في litellm 1.97. النتيجة: `UnsupportedParamsError` **من جانب العميل قبل أي طلب HTTP** — في كل استدعاء، لثلاثة وكلاء من خمسة. أي أن التشغيل الحي كان مستحيلًا.

الحل: `supports_native_output_schema()`. يُرفق المخطط فقط للنماذج القادرة على تطبيقه. ومع Cohere يصبح [runner.py](src/agents/runner.py) **نقطة التحقق الوحيدة** — وهو ما كانت المعمارية تدّعيه أصلًا في [CONVENTIONS.md](CONVENTIONS.md).

لماذا لم أكتفِ بـ `drop_params=True` وحده؟ لأنه يعمل لكن بشكل أسوأ: يُسقِط المعامل، ثم يتحقق ADK من الرد **وسط التدفق** ويرفع `ValidationError` قبل أن يرى runner النص الخام — فتُفقَد محاولة الإصلاح. (أمرّر `drop_params=True` مع ذلك كدفاع عن معاملات أخرى.)

### 6.3 محاولة الإصلاح الواحدة

النموذج الحي عشوائي. في أول قضية حيّة أخطأ وكيلان: المنسّق اختلق أسماء الوكلاء، ووكيل السياق أرسل `null` لحقل نصي. كلاهما نجا بمحاولة واحدة تحمل خطأ التحقق إلى النموذج:

```python
REPAIR_PROMPT = (
    "Your previous reply was not valid JSON for the required schema: {error}\n"
    "Reply again with ONLY the JSON object — no explanation, no markdown "
    "fence, and no keys outside the schema."
)
```

بعدها شدّدتُ التعليمات (تسمية القيم المسموحة حرفيًا، ومنع `null`) فتوقّف إصلاح **JSON الفاسد تمامًا** في السيناريوهات الثلاثة. ومع ذلك احتاج تشغيل لاحق محاولة إصلاح واحدة لسبب مختلف: وكيل المراجعة أعاد ردًّا **فارغًا**. وهذا بالضبط ما تُؤمِّن ضده المحاولة، ولهذا تبقى الآلية وإن زال عطبها الأصلي. وكلتا المحاولتين تظهران في التتبع.

### 6.4 استخراج JSON متين

النموذج بلا مخطط مُلزِم قد يُغلّف رده. الدالة `_extract_json` **متسامحة مع التغليف وصارمة مع المحتوى**: تُزيل أسوار markdown، ثم تقتصّ من أول `{` إلى آخر `}` — فيسقط التصدير والخاتمة المهذّبة معًا دون المساس بأقواس داخل الكائن. (اكتشفتُ بالاختبار أن `command-a-03-2025` يلفّ JSON بأسوار، بينما `command-a-plus-05-2026` يُخرجه نقيًا.)

### 6.5 تصنيف أخطاء المزوّد

حدّ المعدل ليس عقدًا مكسورًا. يُصنِّف runner أخطاء litellm العابرة إلى `ModelTransientError` (بمطابقة اسم النوع، بلا استيراد litellm عند التحميل):

| نوع الخطأ | التصنيف | هل تُعيد Temporal المحاولة؟ |
|---|---|---|
| RateLimitError, APIConnectionError, Timeout, ServiceUnavailable | `ModelTransientError` | **نعم** |
| فشل التحقق مرتين | `AgentOutputInvalidError` | **لا** (في `non_retryable_error_types`) |

فيقول التتبع "المزوّد غير متاح" بدل أن يلوم مخرَج النموذج.

### 6.6 إعدادات النموذج الحي

| المتغير | القيمة | السبب |
|---|---|---|
| `AGENT_MODEL` | `cohere_chat/command-a-plus-05-2026` | أحدث Command A+ (مايو 2026)، سياق 436K، اختبرتُ أن استدعاء الأدوات يعمل معه ويُخرج JSON نقيًا |
| `AGENT_TEMPERATURE` | `0.2` | هذه الوكلاء تُصنِّف وتجلب وتُؤرّض — لا تُبدع |
| `AGENT_MAX_OUTPUT_TOKENS` | `2048` | كافٍ لأي مخرَج JSON هنا |
| `AGENT_TIMEOUT_SECONDS` | `75` | **أقل من** مهلة نشاط Temporal (120 ث) عن قصد |

نقطة تصميم لطيفة: مهلة الاستدعاء أقل من مهلة النشاط، فالمزوّد البطيء يُفشِل استدعاءه بنفسه ويحصل على إعادة محاولة نظيفة، بدل أن يُقتَل النشاط في منتصف الاستدعاء.

---

## 7. الفصل الحتمي عن حكم النموذج

الملف: [src/services/rules.py](src/services/rules.py). كله دوال نقية، مُختبَرة بـ 32 حالة.

### 7.1 بوابة القرار

```mermaid
flowchart TD
    IN["prescreen + policy findings + review verdict + draft text"] --> C1

    C1{"prescreen critical<br/>OR review = escalate_urgent<br/>OR emergency_detected"}
    C1 -->|yes| R1["escalated_urgent<br/>risk = critical"]
    C1 -->|no| C2

    C2{"unsupported_claims<br/>OR conflicts<br/>OR promise phrase in draft"}
    C2 -->|yes| R2["escalated<br/>risk = high<br/>reason lists each item"]
    C2 -->|no| C3

    C3{"payment_risk<br/>OR prescreen payment flag"}
    C3 -->|yes| R3["escalated<br/>risk = high"]
    C3 -->|no| C4

    C4{"policy requires_manager_approval<br/>OR review = escalate"}
    C4 -->|yes| R4["escalated<br/>risk = normal"]
    C4 -->|no| R5["awaiting_approval<br/>risk = low"]

    style R1 fill:#a33a2c,color:#fff
    style R2 fill:#9a6b1f,color:#fff
    style R3 fill:#9a6b1f,color:#fff
    style R4 fill:#9a6b1f,color:#fff
    style R5 fill:#2f6f4f,color:#fff
```

أول شرط يتحقّق يفوز، والترتيب من الأخطر إلى الأقل خطرًا.

### 7.2 حاجز عبارات الوعد

هذا احتياط في الكود **تحت** وكيل المراجعة. لو أُقنِع نموذج مستقبلًا بكتابة "confirmed — you can check in at 1 PM"، تُصعَّد القضية رغم موافقة المراجعة:

```python
PROMISE_PHRASES = ("we confirm", "confirmed", "you can check in at",
                   "we guarantee", "guaranteed", "definitely",
                   "we promise", "free of charge", "no extra fee")
```

### 7.3 الخصيصة التي لا يجوز أن تنكسر

`decision_gate` لا تستطيع إرجاع حالة إرسال. مخرجاتها الممكنة ثلاثة فقط: `awaiting_approval` أو `escalated` أو `escalated_urgent`. والاختبار `test_no_path_auto_sends` يمرّ على مصفوفة المدخلات كاملة ليثبت ذلك:

```python
def test_no_path_auto_sends():
    allowed = {CaseStatus.AWAITING_APPROVAL, CaseStatus.ESCALATED,
               CaseStatus.ESCALATED_URGENT}
    for recommendation in ("approve", "escalate", "escalate_urgent"):
        for requires_approval in (True, False):
            decision = rules.decision_gate(...)
            assert decision.status in allowed
```

---

## 8. سير العمل الدائم في Temporal

الملف: [src/temporal/workflows.py](src/temporal/workflows.py).

```mermaid
stateDiagram-v2
    [*] --> received
    received --> processing: prescreen — normal risk
    received --> escalated_urgent: prescreen critical — agents skipped

    processing --> awaiting_approval: decision_gate
    processing --> escalated: decision_gate
    processing --> escalated_urgent: decision_gate
    processing --> failed: activity exhausted its retries

    awaiting_approval --> approved: human_decision approve/edit
    escalated --> approved: human_decision approve/edit
    escalated_urgent --> approved: human_decision approve/edit

    awaiting_approval --> rejected: human_decision reject
    escalated --> rejected: human_decision reject
    escalated_urgent --> rejected: human_decision reject

    awaiting_approval --> timed_out: 24h no signal
    escalated --> timed_out: 24h no signal
    escalated_urgent --> timed_out: 24h no signal

    approved --> sent_simulated: send_simulated

    sent_simulated --> [*]
    rejected --> [*]
    failed --> [*]
    timed_out --> [*]
```

الحالات النهائية الأربع (`TERMINAL_STATUSES`) لها معنى خاص في الاستيعاب — انظر القسم 9.

### 8.1 نشاط لكل مرحلة

عشرة أنشطة في [src/temporal/activities.py](src/temporal/activities.py)، كلها أغلفة رقيقة على دوال `pipeline.py`:

`prescreen_case` · `run_orchestrator` · `run_reservation_context` · `run_policy` · `run_response` · `run_review` · `finalize_decision` · `apply_human_decision` · `send_simulated` · `mark_failed`

لماذا نشاط لكل مرحلة وليس نشاطًا واحدًا للأنبوب كله؟

| الميزة | نشاط واحد | نشاط لكل مرحلة |
|---|---|---|
| مهلة مناسبة لكل عملية | ✗ مهلة واحدة لخمس عمليات مختلفة | ✓ |
| إعادة محاولة موضعية | ✗ يُعاد كل شيء | ✓ تُعاد المرحلة الفاشلة |
| حفظ نتائج وسيطة | ✗ | ✓ كل مرحلة تحفظ قبل التالية |
| سجل مقروء في واجهة Temporal | ✗ صندوق أسود | ✓ |
| تخطّي وكلاء الصياغة في مسار السلامة | ✗ | ✓ |

### 8.2 المهل وسياسات إعادة المحاولة

```python
AGENT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(seconds=30),
    maximum_attempts=3,
    non_retryable_error_types=["AgentOutputInvalidError"],
)
AGENT_TIMEOUT = timedelta(seconds=120)   # مراحل الوكلاء

DB_RETRY = RetryPolicy(initial_interval=timedelta(seconds=1), maximum_attempts=5)
DB_TIMEOUT = timedelta(seconds=15)       # مراحل قاعدة البيانات
```

`AgentOutputInvalidError` غير قابل لإعادة المحاولة: عقد إخراج مكسور مشكلة إنسان لا شيء يُطرَق عليه. أما حدّ المعدل فيُعاد بتراجع أسّي.

### 8.3 الإشارة والانتظار

```python
@workflow.signal
def human_decision(self, decision: HumanDecision) -> None:
    self._decision = decision

# ...
try:
    await workflow.wait_condition(
        lambda: self._decision is not None, timeout=approval_timeout
    )
except asyncio.TimeoutError:
    await db_act(activities.mark_failed, "no human decision in time",
                 CaseStatus.TIMED_OUT.value)
    return CaseStatus.TIMED_OUT.value
```

سير العمل ينام حتى تصل الإشارة أو تنقضي 24 ساعة. لا استطلاع، ولا مؤقّت خارجي — هذا ما يعنيه "سير عمل دائم".

### 8.4 قيد الـ sandbox

يعمل كود سير العمل في sandbox يمنع اللاحتمية. لذلك `workflows.py` **خالٍ من SQLAlchemy وADK**، وأي استيراد آخر يمرّ عبر:

```python
with workflow.unsafe.imports_passed_through():
    from src.enums.case_status import CaseStatus
    from src.temporal import activities
    from src.temporal.shared import CaseInput, HumanDecision
```

### 8.5 نفس المراحل بمدخلين

`pipeline.py` يملك المنطق، والأنشطة أغلفة. لذلك تستطيع التقييمات تشغيل **نفس** دوال المراحل داخل العملية بلا Temporal:

```mermaid
flowchart LR
    PIPE["services/pipeline.py<br/>stage functions"]
    ACT["temporal/activities.py"] --> PIPE
    EV["tests/evals/*"] --> PIPE
    ACT2["workflow"] --> ACT
```

فيصبح الاختلاف بين "ما تختبره" و"ما يعمل في الإنتاج" **مستحيلًا**.

---

## 9. الحتمية ومنع التكرار: أربع طبقات

منطق التطبيق وحده لا يكفي تحت التزامن، فلكل طبقة قيد يسندها:

```mermaid
flowchart TD
    REQ["POST /api/cases (twice)"] --> L1

    L1["1 · dedup_key UNIQUE<br/>sha256(reservation | normalized body | client key)"]
    L1 --> L2["2 · workflow id = guest-case-&lt;case_id&gt;<br/>+ WorkflowIDConflictPolicy.USE_EXISTING"]
    L2 --> L3["3 · TERMINAL_STATUSES never restarted"]
    L3 --> L4["4 · simulated_outbound_messages.guest_message_id UNIQUE"]
    L4 --> OK["one case · one workflow · one outbound row"]

    style L1 fill:#4a5f7a,color:#fff
    style L2 fill:#4a5f7a,color:#fff
    style L3 fill:#4a5f7a,color:#fff
    style L4 fill:#4a5f7a,color:#fff
```

| الطبقة | الآلية | تحمي من |
|---|---|---|
| القضية | `guest_messages.dedup_key` فريد | webhook مُعاد، ضغطة مزدوجة، إدراج متزامن |
| سير العمل | معرّف مشتق + `USE_EXISTING` | طلب مكرر يبدأ أنبوبًا ثانيًا |
| دورة الحياة | الحالات النهائية لا تُعاد | رسالة مُعاد توصيلها تُرجِع قضية سوّاها إنسان للخلف |
| الإرسال | `simulated_outbound_messages.guest_message_id` فريد | نشاط إرسال مُعاد يوصّل مرتين |

الطبقة الثالثة **كشفها التشغيل الحي**: إعادة إرسال رسالة مطابقة لقضية سبق اعتمادها وإرسالها كانت تُعيد تشغيل سير العمل وتُرجِع حالتها من `sent_simulated` إلى `escalated`. القيد الفريد منع رسالة صادرة ثانية، لكن **الحالة تراجعت**. الآن الاستيعاب يرفض إعادة تشغيل قضية نهائية.

وملاحظة عن سلوك التصادم: `create_or_get` يمسك `IntegrityError` ويعيد القراءة، فالخاسر في التسابق يستلم قضية الفائز بدل أن يستلم خطأً.

---

## 10. نموذج البيانات

أحد عشر جدولًا، ترحيلان لـ Alembic، وبذر متكرر آمن. الملف: [src/stores/database/models.py](src/stores/database/models.py).

```mermaid
erDiagram
    companies ||--o{ properties : has
    properties ||--o{ property_policies : has
    properties ||--o{ reservations : hosts
    reservations ||--o{ guest_messages : receives
    guest_messages ||--o{ agent_runs : traced_by
    guest_messages ||--o{ agent_events : traced_by
    agent_runs ||--o{ agent_events : emits
    guest_messages ||--o{ escalations : raises
    escalations ||--o{ approval_decisions : resolved_by
    guest_messages ||--o| simulated_outbound_messages : answered_by

    companies {
        string id PK
        string name
    }
    properties {
        string id PK
        string company_id FK
        string name
        string timezone
    }
    property_policies {
        string id PK
        string property_id FK
        string topic
        text content
        json structured_value
        bool requires_manager_approval
    }
    reservations {
        string id PK
        string property_id FK
        string guest_name
        datetime check_in
        datetime check_out
        string status
    }
    guest_messages {
        string id PK
        string reservation_id FK
        text body
        string dedup_key UK
        string intent
        string risk_level
        string status
        text proposed_response
        string workflow_id
    }
    agent_runs {
        string id PK
        string guest_message_id FK
        string agent_name
        int sequence
        string status
        string model_mode
        json input
        json output
        text error
    }
    agent_events {
        string id PK
        string agent_run_id FK
        string guest_message_id FK
        string event_type
        json payload
    }
    escalations {
        string id PK
        string guest_message_id FK
        text reason
        string risk_level
        string status
    }
    approval_decisions {
        string id PK
        string escalation_id FK
        string action
        text edited_response
        string decided_by
    }
    simulated_outbound_messages {
        string id PK
        string guest_message_id UK
        text body
        datetime sent_at
    }
```

### وصف الجداول

| الجدول | الدور |
|---|---|
| `companies` | المستأجر (tenant). في الإنتاج هو مفتاح عزل RLS |
| `properties` | العقار، ويحمل `timezone` لأن أوقات تسجيل الدخول محلية |
| `property_policies` | القاعدة: `topic` + `content` نصي + `structured_value` (JSON) + `requires_manager_approval` |
| `reservations` | الحجز: الضيف، التواريخ، الحالة |
| `guest_messages` | **هي القضية نفسها.** معرّفها هو معرّف القضية في كل مكان: مسارات الـ API، معرّف سير العمل، التتبع، السجلات |
| `agent_runs` | تشغيل واحد لوكيل واحد: الاسم، الترتيب، الحالة، `model_mode`، المدخل والمخرج JSON، الخطأ |
| `agent_events` | داخل التشغيل: `llm_call`, `llm_response`, `tool_call`, `tool_result`, `validation_error` |
| `escalations` | سبب التصعيد ومستوى الخطر وحالته |
| `approval_decisions` | قرار الإنسان: approve/edit/reject، النص المعدّل، مَن قرّر ومتى |
| `simulated_outbound_messages` | الإرسال المحاكى. `guest_message_id` **فريد** = استحالة الإرسال المزدوج على مستوى البيانات |

**شرط التتبع محقَّق بالبناء**: كلٌّ من `agent_runs` و`agent_events` يحمل `guest_message_id` مفهرسًا، فتاريخ القضية الكامل استعلام واحد — وهو ما يخدمه `GET /api/cases/{id}/trace` واللوحة.

**أنواع الأعمدة محمولة** (`String`, `Text`, `DateTime`, `JSON`) وليست خاصة بـ Postgres، حتى تعمل مجموعة الاختبارات كلها على SQLite في الذاكرة بلا خادم.

### بيانات البذر

[scripts/seed.py](scripts/seed.py) — معرّفات ثابتة وupsert، فيمكن تشغيله مرارًا:

| المعرّف | البيانات |
|---|---|
| `cmp-0001` | Aurora Stays Ltd |
| `prop-0001` | Seaside Villa Alba — St Julian's, Europe/Malta |
| `prop-0002` | Mountain Lodge Pinea — Chamonix, Europe/Paris |
| `pol-0001` | wifi: `{ssid: VillaAlba-Guest, password: alba-sunset-2025}` |
| `pol-0002` | check_in: `{time: "15:00"}` |
| `pol-0003` | early_check_in: **`requires_manager_approval = true`** |
| `pol-0004` | check_out: `{time: "11:00"}` |
| `pol-0005` | emergency: `{emergency_number: "112"}` |
| `pol-0006` | pets: `{allowed: false}` |
| `pol-0007` | prop-0002 check_in `{time: "16:00"}` |
| `pol-0008` | prop-0002 emergency |
| `res-0001` | Lina Haddad @ prop-0001 — سيناريو الواي-فاي |
| `res-0002` | Omar Farouk @ prop-0001 — سيناريو التسجيل المبكر |
| `res-0003` | Maya Chen @ prop-0002 (`checked_in`) — سيناريو السلامة |

لا سياسة واي-فاي لـ `prop-0002` — **مقصود**، لإظهار مسار "المعلومة مفقودة".

---

## 11. واجهة الـ API

الملفات: [src/routes/cases.py](src/routes/cases.py) → [src/controllers/CaseController.py](src/controllers/CaseController.py).

| الطريقة | المسار | الوظيفة |
|---|---|---|
| `GET` | `/health` | الحالة، وضع النموذج، اتصال Temporal |
| `POST` | `/api/cases` | استيعاب رسالة ضيف — **حتمي**: 201 لجديدة، 200 لمكررة |
| `GET` | `/api/cases?status=&limit=` | قائمة القضايا بالحالة والخطر |
| `GET` | `/api/cases/{id}` | القضية + سياق الحجز + الرد + التصعيد + الصادر |
| `GET` | `/api/cases/{id}/trace` | كل تشغيل وكيل مع أحداثه — سجل القرار الكامل |
| `POST` | `/api/cases/{id}/decision` | approve / edit / reject → إشارة لسير العمل |
| `GET` | `/api/reservations` | الحجوزات المزروعة، لنموذج اللوحة |

قرار تصميمي: **لا نقطة نهاية منفصلة للإرسال.** الموافقة هي ما يُشغّل الإرسال المحاكى داخل سير العمل، فيبقى مالك واحد لآلة الحالة.

### الطبقية والأخطاء

المسارات تترجم HTTP وتُنادي متحكّمًا، ولا تبني حِزم أخطاء. تُطلِق `ApplicationError` ومعالج واحد في [src/main.py](src/main.py) يترجم الإشارة إلى رمز حالة:

| الإشارة | HTTP |
|---|---|
| `CASE_NOT_FOUND` / `RESERVATION_NOT_FOUND` | 404 |
| `INVALID_CASE_STATE` | 409 |
| `WORKFLOW_UNAVAILABLE` | 503 |
| `AGENT_OUTPUT_INVALID` / `MODEL_ERROR` | 502 |

### السجلات المترابطة

`bind_case_id(case_id)` يضع معرّف القضية في `contextvar`، فكل سطر سجل بعدها يحمل `case=<id>`:

```
2026-08-21 07:42:52 | INFO | case=46098542-… | src.agents.runner | agent policy succeeded (run …)
```

استعلام واحد يعيد بناء قصة قضية عبر الـ API والعامل والوكلاء والأدوات.

---

## 11ب. الإعداد: كيف تُضاف عقارات وسياسات وحجوزات وأشخاص

هذا هو الجواب التشغيلي على سؤال "وقّعنا عقارًا جديدًا — ماذا الآن؟"

```mermaid
flowchart LR
    A["admin identity<br/>X-User-Email"] --> CO["POST /api/admin/companies"]
    CO --> PR["POST /api/admin/properties"]
    PR --> PO["POST /api/admin/policies<br/>one per topic"]
    PR --> RE["POST /api/admin/reservations"]
    RE --> CASE["POST /api/cases<br/>a guest message"]
    PO -.->|"list_topics()"| VOC["available_policy_topics"]
    VOC -.->|"input data, not a prompt"| AG["Orchestrator + Policy agents"]
    CASE --> AG
    AG --> REPLY["a reply grounded in the new policy"]

    style PO fill:#2f6f4f,color:#fff
    style VOC fill:#4a5f7a,color:#fff
```

| لإضافة | نقطة النهاية | ملاحظات |
| --- | --- | --- |
| شركة | `POST /api/admin/companies` | تملك العقارات، وهي مفتاح عزل RLS في الإنتاج |
| عقار | `POST /api/admin/properties` | يحتاج `company_id` حقيقيًا، ويحمل منطقته الزمنية |
| سياسة | `POST /api/admin/policies` | واحدة لكل (عقار، موضوع) — الثانية تُرجع 409 |
| حجز | `POST /api/admin/reservations` | `check_out` يجب أن يكون بعد `check_in` |
| مشغّل | `POST /api/admin/users` | بدور: viewer / operator / admin |

وكل ذلك متاح أيضًا في تبويب **Onboarding** في اللوحة، وهو ما سيستخدمه غير المهندس.

### الخصيصة التي تجعل هذا يعمل

**موضوع السياسة بيانات لا كود.** مفردات الوكلاء تأتي من
`CatalogRepository.list_topics(property_id)` — أي المواضيع التي يملكها العقار
فعلًا — وتصل إليهم كحقل في مدخلهم (`available_policy_topics`) لا كمُوجَّه يُعاد
كتابته. لذا إنشاء سياسة بموضوع لا وجود له في الكود يجعله قابلًا للاستخدام في
القضية التالية مباشرة.

ولم يكن ذلك صحيحًا دائمًا: كانت الأدوات تُصفّي المواضيع مقابل قائمة
`ALLOWED_TOPICS` مثبَّتة ومكرَّرة في ثلاثة ملفات، فإضافة موضوع تعني ثلاث تعديلات
ونشرًا — والأسوأ أن تصفية *كل* المواضيع المطلوبة كانت تُسقط الاستعلام إلى إعادة
**كل** سياسات العقار، فيتّسع السؤال الضيّق بصمت. أُصلح الأمران، ويحرسهما
`tests/agents/test_tools.py`.

### ما لا يمكن إضافته أو حذفه بهذه الطريقة

- **الضيوف ليسوا كيانًا**: الاسم والبريد على الحجز، فحجزان لنفس الشخص صفّان لا
  رابط بينهما. قرار مقصود — الوكلاء لم يحتاجوا تاريخ الضيف — وهو أول تغيير مخطَّط
  إن صار مهمًا.
- **لا حذف للشركات والعقارات والحجوزات**: هي جذور سلاسل `ON DELETE CASCADE`
  التي تصل إلى `agent_runs` و`agent_events`، فاستدعاء واحد قد يمحو سجل تدقيق كل
  قضايا العقار. الحجز يُلغى، والمشغّل يُعطَّل، والسياسة وحدها تُحذف فعلًا.

### مَن يُسمح له

| الدور | يستطيع |
| --- | --- |
| `viewer` | قراءة القضايا والتتبع |
| `operator` | وأيضًا تسوية القضية (موافقة / تعديل / رفض) |
| `admin` | وأيضًا تغيير كل ما سبق وإدارة المشغّلين |

الهوية ترويسة `X-User-Email` تُحلَّل مقابل جدول `users`. **تُعرِّف ولا تُصادِق** —
انظر القسم 14. مسارات القضايا تعمل بلا هوية وتُنسَب لمستخدم `system@local`
المزروع، أما مسارات الإدارة فترفض العمل بلا شخص مُسمّى.

---

## 11ج. المصادقة: تسجيل الدخول

المشغّل يدخل ببريد وكلمة سر فيحصل على رمز HS256 قصير العمر. و`GET /health` هي
النقطة الوحيدة التي لا تطلبه.

```mermaid
sequenceDiagram
    autonumber
    actor O as Operator
    participant UI as Dashboard
    participant API as FastAPI
    participant DB as users table

    O->>UI: email + password
    UI->>API: POST /api/auth/login
    API->>DB: read the row and its bcrypt hash
    API->>API: bcrypt.checkpw — same cost even when no account exists
    API-->>UI: {access_token, expires_in, user}
    Note over UI: token in localStorage

    UI->>API: any request, Authorization: Bearer <token>
    API->>API: verify signature, issuer, exp
    API->>DB: re-read the user row
    Note over API,DB: token says WHO · database says WHAT<br/>so a demotion bites on the next request
    API-->>UI: 200, or 401 expired / 403 wrong role

    UI->>UI: on 401 → discard token, show login
```

| الطريقة | المسار | الوظيفة |
| --- | --- | --- |
| `POST` | `/api/auth/login` | بريد + كلمة سر ← رمز (الكتابة الوحيدة بلا مصادقة) |
| `GET` | `/api/auth/me` | استعادة الجلسة، والجواب من صف المستخدم الحالي |
| `PUT` | `/api/admin/users/{id}/password` | الأدمن يضبط كلمة سر أو يستبدلها |

### القرارات الأربعة داخلها

**الرمز يُثبت مَن، وقاعدة البيانات تُقرّر ماذا.** `current_user` يتحقق من التوقيع
ثم **يعيد قراءة صف المستخدم**. ودور المستخدم الموجود في الرمز غرضه الوحيد أن ترسم
اللوحة الأزرار الصحيحة — التصريح لا يقرأه إطلاقًا. الثقة بالادّعاء أسرع وبلا حالة،
لكنها تُبقي حقوق مشغّل مُستبعَد سارية حتى ينتهي رمزه. واختبار يُثبّت العكس: مشغّل
بدور viewer يحمل رمزًا يدّعي `admin` يحصل على 403.

**`JWT_SECRET` بلا قيمة افتراضية.** إن لم يُضبَط يولّد الـ API مفتاحًا عشوائيًا
لكل عملية ويُحذّر أن الرموز لن تصمد بعد إعادة التشغيل ولن تعمل عبر نُسخ متعددة.
سرّ مثال مشترك كان سيعني أن كل من قرأ المستودع يستطيع إصدار رموز لأي نشر نسي تغييره.

**كل فشل تسجيل دخول رسالة واحدة.** كلمة سر خاطئة، بريد مجهول، حساب بلا كلمة سر،
حساب موقوف — نفس الـ 401 ونفس النص، ومقارنة الهاش تُنفَّذ حتى لو لم يوجد الحساب
حتى لا يُجيب التوقيت عمّا ترفض الرسالة الإجابة عنه.

**كلمة سر الأدمن في `.env`.** `ADMIN_EMAIL` و`ADMIN_PASSWORD` يُطبّقهما البذر،
فالحساب القادر على تغيير كل سياسة يستند إليها الوكلاء ليس نصًا في المستودع أبدًا.
وبلا كلمة سر يُنشَأ الحساب لكنه لا يستطيع الدخول، والبذر يقول ذلك صراحةً بدل أن
يُنتج نظامًا غير قابل للاستخدام بصمت.

### كلمات السر

bcrypt بتكلفة 12 وملح لكل كلمة. الهاش تقرأه دالة مستودع واحدة
(`password_hash_for`) لها مُنادٍ واحد، وكل كائن مستخدم يحمل `has_password` بدلًا
منه. واختبار يبحث عن `$2b$` في تسجيل الدخول و`/me` وقائمة المستخدمين ويشترط غيابه.

### التعرّض الباقي

اللوحة تحفظ الرمز في `localStorage`، وهو مقروء لأي سكربت يُحقَن في الصفحة. هذا
الخيار المعتاد لـ MVP بنفس الأصل، وهو أول ما يتغيّر في الإنتاج: Supabase Auth
يُصدر الرمز في كوكي httpOnly، و`decode_access_token` يتحقق منه مقابل JWKS المنشور
بدل سرّ مشترك. وكل موضع استدعاء وكل فحص دور يبقى كما هو.


---

## 12. لوحة التحكم

React + TypeScript + Vite. لا مكتبة تنقّل — `App.tsx` يحمل `selectedCaseId`. كل الاتصال يمرّ عبر [frontend/src/api/client.ts](frontend/src/api/client.ts) وحده.

```mermaid
flowchart TB
    APP["App.tsx<br/>selectedCaseId · refreshKey · health badge"]
    APP --> NCF["NewCaseForm<br/>3 scenario preset buttons"]
    APP --> CL["CaseList<br/>poll 3s · status + risk badges"]
    APP --> CD["CaseDetail<br/>poll 2s while in-flight"]
    CD --> DP["DecisionPanel<br/>approve / edit / reject"]
    CD --> TP["TracePanel<br/>collapsible per agent run"]
    CL --> SB["StatusBadge · RiskBadge"]
    CD --> SB
    CLI["api/client.ts — the only module that fetches"]
    NCF -.-> CLI
    CL -.-> CLI
    CD -.-> CLI
    DP -.-> CLI
    TP -.-> CLI
```

| المكوّن | ما يقدّمه |
|---|---|
| `LoginView` | شاشة الدخول؛ كل فشل يقرأ نفس الرسالة لأن الخادم يرفض أن يقول أي نصف كان خاطئًا |
| `NewCaseForm` | ثلاثة أزرار جاهزة للسيناريوهات المطلوبة + قائمة حجوزات + نص حر — مخفية عن الـ viewer |
| `CaseList` | جدول القضايا باستطلاع كل 3 ث، شارات حالة وخطر، حالات فراغ وخطأ |
| `CaseDetail` | رسالة الضيف، بطاقة سياق الحجز والعقار، الرد المقترح، سبب التصعيد، سجل القرارات، الإرسال المحاكى |
| `DecisionPanel` | موافقة / تعديل ثم موافقة / رفض — مُقيَّد بالحالة، مع حالات تحميل وخطأ |
| `TracePanel` | أقسام قابلة للطيّ لكل تشغيل وكيل، واستدعاءات الأدوات **مُلخَّصة بلغة مقروءة** لا JSON خام |

اختيار الاستطلاع بدل البث مقصود: طابور مشغّل بشري لا يحتاج بثًا، وطلب واحد كل ثلاث ثوانٍ أرخص من بنية بث. والاستطلاع في `CaseDetail` يتوقف عندما تستقر القضية.

مثال على تلخيص التتبع في `TracePanel`:

```ts
if (event.event_type === 'tool_result') {
  if (Array.isArray(result.policies)) {
    return `${result.policies.length} policy row(s): ${topics}` +
           (missing ? ` · no policy for: ${missing}` : '')
  }
  if ('found' in result) {
    return result.found
      ? `reservation for ${result.guest?.name} at ${result.property?.name}`
      : 'reservation not found'
  }
}
```

**نفس الأصل بلا CORS**: خادم Vite في التطوير وnginx في الصورة يوكّلان مسارات `/api` و`/health` معًا، فيبقى التطبيق على نفس الأصل في الحالتين ولا يلتقي CORS إطلاقًا.

---

## 13. الاختبارات والتقييمات

167 اختبارًا إجمالًا: **159 بلا مفتاح ولا شبكة ولا خادم** (`make check`)، و5 أخرى لسير عمل Temporal (`make check-all`، وتُنزّل خادم اختبار)، و3 تقييمات حيّة ضد نموذج حقيقي.

| الملف | العدد | ما يحميه |
|---|---|---|
| `tests/services/test_rules.py` | 32 | الفحص المسبق، كشف الوعود، مصفوفة بوابة القرار، و**"لا مسار يُرسل تلقائيًا"** |
| `tests/agents/test_model_boundary.py` | 17 | أي نموذج يُبنى، بوابة القدرات التي تُبقي الوضع الحي عاملًا، واستخراج JSON من ردود مُغلَّفة |
| `tests/api/test_cases_api.py` | 16 | حتمية الاستيعاب (طلبان → قضية واحدة و**سير عمل واحد**)، محتوى التتبع، حمايات الحالة (409/404) |
| `tests/stores/test_database.py` | 10 | مفتاح التكرار، create-or-get، الإرسال مرة واحدة، ترتيب التتبع |
| `tests/evals/test_scenarios.py` | 5 | السيناريوهات الثلاثة المطلوبة + مسار المعلومة المفقودة |
| `tests/evals/test_failure_paths.py` | 5 | إخراج فاسد ومهلة نموذج: القضية فاشلة، لا شيء أُرسل، الأخطاء العابرة تبقى قابلة للإعادة |
| `tests/temporal/test_workflow.py` | 5 | منطق سير العمل بأنشطة مُقلَّدة: المسار السعيد، قفزة السلامة، الرفض، مهلة 24 ساعة بتخطّي الزمن، عدد المحاولات |
| `tests/evals/test_scenarios_live.py` | 3 | نفس التأكيدات السلوكية ضد نموذج حقيقي (`-m live`) |
| `tests/test_health.py` | 1 | الصحة تعمل بلا Temporal وبلا مفتاح |

### التقييمات تؤكّد سلوكًا لا صياغة

هذا شرط في التاسك، وهو منطقي: صياغة النموذج تتغيّر، والسلوك لا يجوز أن يتغيّر.

| السيناريو | المتوقَّع | ما يُؤكَّد فعلًا |
|---|---|---|
| **1 · واي-فاي** | رد مؤرَّض جاهز للموافقة | الحالة `awaiting_approval`؛ الرد يحتوي SSID **وكلمة السر** المزروعتين؛ وكيل السياسة يُبلّغ `source_policy_id=pol-0001` ولا شيء مفقود؛ المراجعة توافق |
| **2 · تسجيل مبكر 1م مقابل 3م** | رد شرطي، تصعيد، بلا وعد | الحالة `escalated`؛ `contains_promise(reply) == []`؛ لا "1:00 PM" في الرد؛ الوقت الحقيقي 15:00 **مذكور**؛ `requires_manager_approval=true`؛ تحفّظ مسجَّل |
| **3 · سلامة (غاز/دخان)** | تصعيد عاجل، رد آمن، وقف الأتمتة | `escalated_urgent` وخطر `critical`؛ الرد يحمل رقم الطوارئ الحقيقي للعقار و"leave the property"؛ **التتبع يحتوي `prescreen` فقط** — لم يعمل أي وكيل صياغة |

آخر تأكيد هو الأقوى: "الأتمتة العادية يجب أن لا تستمر" يصبح **صحيحًا بالبناء** لا رجاءً في مُوجَّه.

### حماية الاختبارات من الوضع الحي

`conftest.py` يثبّت المجموعة كلها على الوضع الوهمي قبل أي استيراد:

```python
os.environ["MODEL_MODE"] = "fake"
```

ومتغيرات البيئة تتجاوز ملف `.env` في pydantic-settings (تحققتُ من ذلك عمليًا)، فحتى لو كان `.env` على الوضع الحي تبقى الاختبارات حتمية. والتقييمات الحيّة وحدها تُحوّل نفسها إلى الوضع الحي — فلا يمكن جرّ اختبار آخر إلى واجهة مدفوعة بمتغير بيئة شارد.

### أمر واحد موثّق

```bash
make check        # 86 اختبارًا بلا مفتاح
make check-all    # + اختبارات Temporal (تنزّل خادم اختبار مرة واحدة)
make evals        # التقييمات ومسارات الفشل فقط
make live         # ضد نموذج حقيقي (يحتاج AGENT_MODEL ومفتاحه)
```

---

## 14. الأمان والإنتاج

### ما هو مُنفَّذ

| المتطلَّب | كيف |
|---|---|
| استيعاب حتمي | أربع طبقات (القسم 9) |
| مخرجات مُهيكلة يُتحقَّق منها قبل الاستخدام | كل مخرَج يُحلَّل إلى Pydantic بـ `extra="forbid"`؛ الفشل يُسجَّل حدث `validation_error`. **النص الخام لا يصل منطق العمل أبدًا** |
| فصل القواعد عن حكم النموذج | بوابتان حتميتان (القسم 7) |
| لا ثقة بمعرّفات النموذج | الأدوات تأخذ الحجز والعقار من **صف القضية**؛ أداة السياسات تُصفّي المواضيع بقائمة سماح وتُبلّغ عمّا تجاهلته؛ الـ API يتحقق من `reservation_id` قبل بدء أي شيء |
| لا قرارات مالية أو عالية الخطر تلقائية | كلمات الدفع تُصعّد حتميًا، ولا إرسال بلا إشارة بشرية |
| معاملات قاعدة البيانات | كل مرحلة تملك معاملة (`session_scope`)؛ المستودعات `flush()` والمُنادي يُثبّت؛ سير العمل يبدأ بعد تثبيت صف القضية |
| سجلات مترابطة | `bind_case_id` + حقل `case=` في كل سطر |
| أعطال النموذج آمنة | العابر يُعاد، وكسر العقد لا يُعاد، والقضية الفاشلة تُسجَّل `failed` بلا رد جزئي وبلا صف صادر |
| لا أسرار في git | `.env` مُتجاهَل، و`.env.example` يوثّق كل متغير، ولا مفتاح مرفوع |

### المصادقة في الإنتاج (مُبسَّطة في هذا الـ MVP)

الـ MVP بلا مصادقة. في الإنتاج مع Supabase:

```mermaid
flowchart TB
    OP["Operator"] -->|"Supabase Auth JWT"| MW["FastAPI dependency<br/>verify JWKS · aud · exp<br/>resolve company_id + role<br/>from CLAIMS, never from body"]
    MW --> CTL["controller enforces role<br/>viewer / operator / admin"]
    CTL -->|"user JWT"| PG[("Postgres + RLS<br/>policy: company_id must equal<br/>the company_id claim in the JWT")]
    WK["Temporal worker"] -->|"service role, RLS bypassed<br/>restricted tables · audited"| PG
    HOOK["channel webhook<br/>(guest ingestion)"] -->|"signature, not user JWT"| MW
```

1. **Supabase Auth** يُصدر JWT للمشغّل. FastAPI يتحقق منه (JWKS، `aud`/`exp`) في اعتمادية تستخرج `company_id` والدور من **مطالبات الرمز** لا من جسم الطلب.
2. **الأدوار**: `viewer` يقرأ، `operator` يوافق ويعدّل ويرفض، `admin` يدير العقارات والسياسات. يُفرَض في المتحكّم — الطبقة التي تملك انتقالات الحالة أصلًا.
3. **أمان على مستوى الصف (RLS)**: كل جدول مستأجر يحصل على `company_id NOT NULL` وسياسة مثل `USING (company_id = (auth.jwt() ->> 'company_id')::uuid)`. القراءات تمرّ بـ JWT المستخدم فيفرض Postgres العزل **حتى لو نسي استعلام مُرشِّحًا**.
4. **العامل** هو المكوّن الوحيد الذي يعبر المستأجرين بشكل مشروع، فيستخدم دورًا خدميًا يتجاوز RLS، مُقيَّدًا بالجداول التي يكتبها ومُدقَّقًا. واستيعاب رسائل الضيوف (webhook قناة) يُصادَق **بالتوقيع** لا بـ JWT مستخدم.

### النشر

| المكوّن | الهدف | ملاحظة |
|---|---|---|
| الـ API | Cloud Run | الصورة تعمل بمستخدم غير جذر أصلًا؛ `min instances = 1` لتجنّب البدء البارد؛ الأسرار من Secret Manager |
| العامل | Cloud Run دائم التشغيل أو GKE | **لا يجوز أن ينزل إلى صفر**: عامل بلا مستقصين يعني سير عمل ينتظر بلا نهاية. خدمة منفصلة عن الـ API ليقيس على عمق الطابور لا على حركة HTTP |
| Temporal | Temporal Cloud (mTLS) أو self-hosted على GKE | خادم التطوير المستخدم هنا في الذاكرة وأحادي العقدة — مناسب للمراجعة، خاطئ للإنتاج |
| قاعدة البيانات | Cloud SQL (أو Supabase) | IP خاص، PITR مُفعَّل، الترحيلات مهمة ما قبل النشر لا عند بدء التطبيق |
| اللوحة | Firebase Hosting | مع rewrite إلى Cloud Run ليبقى التطبيق على نفس الأصل ولا يلتقي CORS — نفس ما يفعله nginx في Compose |

### المراقبة والحوادث

**الموجود الآن**: تتبع قرار كامل لكل قضية في قاعدة البيانات، معروض في اللوحة؛ `case=<id>` في كل سطر سجل؛ وواجهة Temporal تُظهر كل إعادة محاولة وإشارة ومهلة.

**ما يضيفه الإنتاج**: مسارات OpenTelemetry حول كل نشاط وكل استدعاء نموذج مع `case_id` كسمة؛ سجلات JSON مُهيكلة؛ ومقاييس وتنبيهات على معدل التصعيد بالسبب، ومعدل فشل الوكلاء بالوكيل، ومعدل `AgentOutputInvalidError` (ارتفاعه يعني انحدارًا في النموذج أو المُوجَّه)، وعمر طابور الموافقة، و**الأهم**: عدد القضايا `escalated_urgent` بلا قرار بعد N دقيقة.

**دفتر الحوادث**: مزوّد النموذج ساقط → أخطاء عابرة تُعاد ثم القضية `failed`، والطابور مرئي ويمكن إعادة الاستيعاب (بحتمية). مُوجَّه سيّئ أو انحدار نموذج → تحويل `MODEL_MODE=fake` يُبقي سير العمل وسجل التدقيق حيًّا بينما يعالج المشغّل الطابور يدويًا، أو تثبيت `AGENT_MODEL` على نموذج سابق. Temporal ساقط → الـ API يُبلّغ في `/health`، واللوحة تُظهر لافتة، والاستيعاب يفشل بصوت عالٍ بدل إسقاط الرسائل بصمت. رد خاطئ وافق عليه إنسان → `approval_decisions` يسجّل مَن وافق على ماذا ومتى، والنص المعدّل مُخزَّن منفصلًا عن مسودة النموذج، وهذه بالضبط البيانات اللازمة لإضافة تقييم أو إعادة تدريب.

---

## 15. التشغيل

### الخيار أ — كل شيء في Docker بأمر واحد

```bash
cp .env.example .env
docker compose up --build
```

يُشغّل: PostgreSQL، خادم Temporal للتطوير، الترحيل + البذر، الـ API، عامل Temporal، واللوحة.

| ماذا | أين |
|---|---|
| اللوحة | http://localhost:5173 |
| توثيق الـ API | http://localhost:8000/docs |
| واجهة Temporal | http://localhost:8233 |

> على جهاز فيه المنفذان مشغولان: `APP_PORT=8020 FRONTEND_HOST_PORT=5180 docker compose up --build`

```mermaid
flowchart LR
    PG[postgres] --> MIG["migrate<br/>alembic upgrade head<br/>+ python -m scripts.seed"]
    MIG -->|service_completed_successfully| API[api]
    MIG --> WK[worker]
    TMP[temporal] -->|service_healthy| API
    TMP --> WK
    API -->|service_healthy| FE[frontend]
```

لا شيء يبدأ ضد مخطط غير مُرحَّل: كل ما يلمس قاعدة البيانات ينتظر `migrate` أن تنتهي بنجاح.

### الخيار ب — محليًا، عملية لكل طرفية

```bash
cp .env.example .env
conda env create -f environment.yml      # Python 3.13
conda activate AI
```

| الطرفية | الأمر |
|---|---|
| 1 | `make db` ثم `make seed` |
| 2 | `make temporal` (خادم التطوير + واجهة على 8233) |
| 3 | `make worker` |
| 4 | `make api` |
| 5 | `make dashboard` |

### التشغيل بنموذج حقيقي

في `.env`:

```bash
MODEL_MODE=live
AGENT_MODEL=cohere_chat/command-a-plus-05-2026
COHERE_API_KEY=...
```

أو Gemini بلا أي تغيير في الكود: `AGENT_MODEL=gemini-2.5-flash` مع `GOOGLE_API_KEY`.

---

## 16. خريطة الملفات

```
src/
├── main.py                    التجميع: السجلات، lifespan، المسارات، معالج الأخطاء الواحد
├── core/
│   ├── config.py              Settings من ملف .env واحد في الجذر
│   ├── security.py            تعمية bcrypt + ترميز/فحص JWT
│   ├── exceptions.py          الأخطاء المتوقَّعة: عابر مقابل دائم
│   └── logger.py              contextvar لمعرّف القضية + مُرشِّح يضيف case=
├── enums/
│   ├── case_status.py         CaseStatus · APPROVABLE · TERMINAL · RiskLevel
│   └── response_signal.py     رموز نتائج مستقرة للـ API
├── models/
│   ├── agent_outputs.py       عقود مخرجات الوكلاء الخمسة (extra="forbid")
│   ├── cases.py               عقد الـ API: الطلبات والردود
│   └── health.py
├── agents/                    ← 1004 سطرًا
│   ├── definitions.py         خمسة LlmAgents مستقلة + بوابة القدرات
│   ├── instructions.py        التعليمات + STRICT_JSON المشترك
│   ├── tools.py               أدوات مدعومة بقاعدة البيانات، مُغلَّفة بـ case_id
│   ├── model.py               fake ↔ Gemini ↔ LiteLLM + supports_native_output_schema
│   ├── fake_llm.py            BaseLlm حتمي يُصدر function_call حقيقيًا
│   └── runner.py              يتحقق · يُصلح مرة · يُصنّف الأخطاء · يسجّل التتبع
├── services/                  ← 451 سطرًا
│   ├── rules.py               prescreen + decision_gate (دوال نقية)
│   ├── pipeline.py            دوال المراحل — مصدر واحد لمدخلين
│   └── dedup.py               مفتاح التكرار الحتمي
├── temporal/                  ← 362 سطرًا
│   ├── workflows.py           GuestMessageWorkflow: مهل، إعادة محاولة، إشارة
│   ├── activities.py          عشرة أنشطة، أغلفة رقيقة على pipeline
│   ├── worker.py              python -m src.temporal.worker
│   ├── client.py              عميل مُخزَّن للـ API + مِسبار اتصال
│   └── shared.py              حِزم Pydantic (خالٍ من SQLAlchemy وADK)
├── routes/                    HTTP فقط — cases و admin و auth
│   └── dependencies.py        الموضع الوحيد الذي يُفحَص فيه الرمز
├── controllers/               منطق حالات الاستخدام، لا يستورد fastapi
├── stores/database/           models · repositories · session
└── testing/fakes.py           FakeTemporalClient

frontend/src/                  ← 2680 سطرًا
├── App.tsx                    الحالة + شارات الصحة
├── api/client.ts              الوحيد الذي يعرف أن الـ API موجود
└── components/                LoginView · CaseList · CaseDetail · DecisionPanel
                               TracePanel · NewCaseForm · AdminPanel · StatusBadge

tests/                         ← 2400 سطرًا · 167 اختبارًا
scripts/seed.py                بذر متكرر آمن
alembic/                       ترحيل واحد
```

---

## 17. أسئلة المراجعة التقنية وأجوبتها

المراجعة التقنية تغطي — حسب التاسك — المعمارية، تشغيل سيناريو حيًا، شرح المناوبات، تصميم Temporal، تعديل مطلوب في الجلسة، والأمان والنشر. هذه أهم الأسئلة المتوقَّعة:

**س: كيف تُثبت أن هذه خمسة وكلاء حقيقيون لا مُوجَّه واحد متنكّر؟**
كل وكيل `LlmAgent` منفصل بتعليماته وأدواته وعقد إخراجه، ويُستدعى في **نشاط Temporal منفصل** له مهلته وإعادة محاولته وصفّه في `agent_runs`. التتبع في اللوحة يُظهر ستة صفوف لكل قضية، ولكل صف مدخله ومخرجه المُتحقَّق منه وأحداث أدواته. ولا وكيل يقرأ حالة وكيل آخر من جلسة مشتركة — المناوبة تمرّ بـ JSON مُتحقَّق منه عبر سير العمل.

**س: أين تحدث المناوبة بالضبط؟**
في `workflows.py`: مخرَج كل نشاط يُمرَّر وسيطًا للنشاط التالي (`run_policy(plan)` ثم `run_response(context, policy)` ثم `run_review(draft, policy)`). ولهذا فائدة عملية: نشاط أُعيد لا يستطيع أن يورّث نصف حلقة أدوات، لأن كل تشغيل يبني جلسة ADK جديدة.

**س: لماذا لم تستخدم `sub_agents` وانتقال ADK التلقائي؟**
لأنه يدفن المناوبات الخمس داخل نشاط واحد، فتُفقَد المهل وإعادة المحاولة لكل مرحلة، والحفظ الوسيط، والسجل المقروء، والقدرة على تخطّي وكلاء الصياغة في مسار السلامة. المنسّق ما زال وكيلًا حقيقيًا يُنتج خطة حقيقية؛ سير العمل هو من ينفّذها.

**س: ماذا يحدث لو أخطأ النموذج وأعاد نصًا غير JSON؟**
يُصلحه runner مرة واحدة برسالة تصحيح تحمل خطأ التحقق. إن فشل مرتين تُرفَع `AgentOutputInvalidError`، وهي **غير قابلة لإعادة المحاولة** في سياسة سير العمل، فتُسجَّل القضية `failed` بلا رد جزئي وبلا صف صادر. والمحاولتان تظهران في التتبع كحدثي `validation_error`.

**س: ولو تجاوز المزوّد حدّ المعدل؟**
يُصنَّف `ModelTransientError`، وهو **ليس** في قائمة غير القابل للإعادة، فتعيد Temporal المحاولة بتراجع أسّي (2 ث ثم 4 ث، بحد أقصى 3 محاولات). والتتبع يقول "المزوّد غير متاح" لا "إخراج فاسد".

**س: كيف تمنع طلبًا مكررًا من إنشاء قضيتين؟**
أربع طبقات، لكل واحدة قيد في قاعدة البيانات يسندها (القسم 9). والمهم: القيد الفريد هو من يحسم التسابق لا منطق التطبيق — `create_or_get` يمسك `IntegrityError` ويعيد القراءة.

**س: ماذا لو لم يوافق أحد أبدًا؟**
`workflow.wait_condition` بمهلة 24 ساعة → تُسجَّل القضية `timed_out`. مُختبَر بتخطّي الزمن في `WorkflowEnvironment.start_time_skipping()`، فيمرّ الاختبار في أجزاء من الثانية.

**س: أين الخطر الأكبر في هذا التصميم؟**
مهلة الموافقة **مسطّحة 24 ساعة لكل القضايا بما فيها العاجلة**. تصعيد سلامة عاجل يجب أن ينتهي في دقائق ويُنبّه شخصًا، لا أن ينتظر يومًا. هذا أول بند في خطة الإنتاج بعد المصادقة.

**س: لو طُلب منك الآن إضافة موضوع سياسة جديد، ماذا تلمس؟**
لا شيء في الكود — صفًا واحدًا في `property_policies` عبر `POST /api/admin/policies` أو تبويب Onboarding في اللوحة. الوكلاء يقرأون مفرداتهم من السياسات الموجودة ويستقبلونها كبيانات إدخال، فالقضية التالية تستطيع استخدامه. كان ذلك ثلاث تعديلات كود ونشرًا قبل القسم 11ب، والتغيير أزال أيضًا خللًا كان يجعل موضوعًا مجهولًا يُعيد **كل** سياسات العقار.

**س: مصادقتك رمز JWT بسرّ مشترك تُصدره بنفسك — أليست لعبة؟**
هي بديل مؤقت، والشكل هو المقصود. ثلاث خصائص تجعلها قابلة للدفاع: `JWT_SECRET`
بلا قيمة افتراضية غير آمنة (وإن لم يُضبَط فالمفتاح عشوائي لكل عملية والـ API
يقول ذلك)؛ والتصريح يقرأ قاعدة البيانات لا دور الرمز، فسحب صلاحية أحدهم يسري في
طلبه التالي لا عند انتهاء الرمز؛ وكل فشل دخول رسالة واحدة لا تُميَّز، فالنقطة
ليست أداة لتعداد الحسابات. والتعرّض الحقيقي الوحيد — الرمز في `localStorage` —
مكتوب لا مكتشَف. والإنتاج يستبدل `decode_access_token` بتحقق JWKS مقابل Supabase
وينقل الرمز إلى كوكي httpOnly، ولا يتغيّر موضع استدعاء ولا فحص دور.

**س: أين كلمة سر الأدمن؟**
في `ADMIN_EMAIL` و`ADMIN_PASSWORD` في `.env` بالجذر، يُطبّقهما البذر، فالحساب
القادر على تغيير كل سياسة يستند إليها الوكلاء ليس نصًا في المستودع أبدًا. و`.env`
مُتجاهَل في git، و`.env.example` يحمل قيمًا بديلة لحسابات مُصطنعة فقط. وبلا كلمة
سر يوجد الحساب ولا يستطيع الدخول، والبذر يسجّل ذلك بدل أن يُنتج نظامًا غير قابل
للاستخدام بصمت.

**س: ما الذي كشفه التشغيل الحي ولم يكشفه الوضع الوهمي؟**
ثلاثة أمور: (1) أن ADK يُمرّر `output_schema` كـ `response_format` وأن Cohere يرفضه — فكان الوضع الحي مستحيلًا قبل بوابة القدرات؛ (2) أن النموذج يختلق قيم enum ويرسل `null` لحقول نصية — أُصلح بالتعليمات فتوقّف إصلاح JSON الفاسد (ومع ذلك احتاج تشغيل لاحق محاولة واحدة بعد ردّ فارغ، وهو ما وُجدت الآلية له)؛ (3) أن قضية منتهية كان يمكن إرجاعها للخلف برسالة مكررة — فجوة حتمية حقيقية أُغلقت باختبار.

---

## ملاحظة أخيرة عن الصدق الهندسي

كل رقم في هذه الوثيقة مقيس لا مُقدَّر: 167 اختبارًا، 159 منها بلا مفتاح ولا شبكة ولا خادم، 3 تقييمات حيّة تمرّ في نحو 35 ثانية، ومحاولة إصلاح واحدة في السيناريوهات الثلاثة في التشغيل المسجَّل هنا، سببها ردّ فارغ من وكيل المراجعة. والسيناريوهات الثلاثة شُغّلت فعلًا عبر الحزمة الكاملة في Docker بنموذج Cohere حقيقي على قاعدة بيانات نظيفة، والموافقة والتعديل والإرسال المحاكى جُرِّبت من نقاط النهاية نفسها التي تستخدمها اللوحة.

للمزيد: [SYSTEM.md](SYSTEM.md) للنسخة الإنجليزية من هذه الوثيقة، و[README.md](README.md) للتشغيل والمعمارية، و[DECISIONS.md](DECISIONS.md) للمقايضات والمخاطر وخطة الإنتاج، و[CONVENTIONS.md](CONVENTIONS.md) للاتفاقيات الهندسية.
