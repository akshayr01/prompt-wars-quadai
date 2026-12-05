"use strict";

(function () {
  const homeSection = document.getElementById("home-section");
  const analyzingSection = document.getElementById("analyzing-section");
  const resultsSection = document.getElementById("results-section");
  const liveStepsList = document.getElementById("live-steps-list");
  const statusBanner = document.getElementById("status-banner");

  const form = document.getElementById("assess-form");
  const messageEl = document.getElementById("message-text");
  const charCountEl = document.getElementById("char-count");
  const riskBadge = document.getElementById("risk-badge");
  const scenarioPill = document.getElementById("scenario-pill");
  const aiModeBadge = document.getElementById("ai-mode-badge");
  const reasoningCard = document.getElementById("reasoning-card");
  const reasoningText = document.getElementById("reasoning-text");
  const agentTracePanel = document.getElementById("agent-trace-panel");
  const agentTraceList = document.getElementById("agent-trace-list");
  const resultsHeadline = document.getElementById("results-headline");
  const resultsSummary = document.getElementById("results-summary");
  const listDoNow = document.getElementById("list-do-now");
  const signalsContainer = document.getElementById("signals-container");
  const blockSignals = document.getElementById("block-signals");
  const listVerify = document.getElementById("list-verify");
  const routesContainer = document.getElementById("routes-container");
  const blockRoutes = document.getElementById("block-routes");
  const listLimits = document.getElementById("list-limits");
  const copyFeedback = document.getElementById("copy-feedback");

  const btnHelpPause = document.getElementById("btn-help-pause");
  const btnMoneySentNow = document.getElementById("btn-money-sent-now");
  const btnSubmitCheck = document.getElementById("btn-submit-check");
  const btnShareSummary = document.getElementById("btn-share-summary");
  const btnStartAgain = document.getElementById("btn-start-again");
  const selectLang = document.getElementById("select-lang");
  const btnTranslate = document.getElementById("btn-translate");
  const chkMoneySent = document.getElementById("chk-money-sent");
  const chkDataShared = document.getElementById("chk-data-shared");

  let inFlight = false;
  let lastRendered = null;
  let lastEnglishResult = null;

  const SAMPLES = {
    official: {
      scenario: "video_call",
      text: "A caller says they are from the police/CBI. They claim my Aadhaar is linked to a parcel containing illegal items. They say I must stay on the video call, must not tell my family, and must transfer money to a 'safe account' within 15 minutes or I will be arrested."
    },
    family: {
      scenario: "active_call",
      text: "Someone who sounds like my daughter says she has been in an accident and needs money immediately. She says not to call her usual number because she has lost her phone and tells me to send the money to a friend's UPI ID."
    },
    bank: {
      scenario: "active_call",
      text: "A caller claiming to be my bank officer says my KYC expired and my account will be frozen within 10 minutes unless I read out the OTP right now and install AnyDesk."
    },
    neutral: {
      scenario: "message",
      text: "Hi Mom, I reached home safely. Let us talk tonight after dinner when you are free."
    }
  };

  const RISK_LABELS = {
    critical: "URGENT RISK — Stop & protect",
    high: "HIGH PRESSURE — Pause before acting",
    caution: "CAUTION — Verify independently",
    unclear: "NO CLEAR PRESSURE FOUND"
  };

  const IMMEDIATE_SAFE_CARD = {
    risk_level: "high",
    model_status: "skipped",
    scenario_label: "Immediate pause (no typing)",
    headline: "Pause right now — you do not have to obey",
    plain_summary: "Take a breath. A real emergency or official matter can always be checked independently.",
    ai_reasoning: "Immediate pause was requested during active pressure, so PAUSE bypassed AI waiting to give you safe steps right away.",
    signals: [],
    do_now: [
      "Do not transfer money or share any code, PIN, password or screen access.",
      "End the call or stop replying if the person is pressuring you. You do not need their permission to disconnect.",
      "Contact the real person or organisation using a number or app you already trust — not details supplied in this conversation.",
      "Ask a trusted person to stay with you while you verify."
    ],
    verify_safely: [
      "Call a family member or friend on a number already saved in your phone.",
      "For banks, open your official banking app yourself or call the number printed on your card."
    ],
    reporting_routes: [
      {
        id: "sanchar_saathi",
        title: "Sanchar Saathi (Chakshu)",
        description: "If no money was lost, you can report suspicious calls or messages on Sanchar Saathi.",
        url: "https://sancharsaathi.gov.in/",
        phone: null
      }
    ],
    limitations: [
      "This check analyses text and context clues only; it cannot prove whether a caller, phone number, or request is genuine.",
      "PAUSE advises you on safety steps; it does not block calls, freeze bank accounts, or file complaints."
    ]
  };

  const IMMEDIATE_LOSS_CARD = {
    risk_level: "critical",
    model_status: "skipped",
    scenario_label: "Urgent post-loss recovery",
    headline: "Act quickly to report and protect your account",
    plain_summary: "Because money was sent or security details were shared, call 1930 immediately and contact your bank independently.",
    ai_reasoning: "Financial loss or credential exposure was reported, so immediate containment via 1930 and your bank takes priority over waiting for analysis.",
    signals: [],
    do_now: [
      "Call India's cyber-fraud helpline 1930 immediately — do not wait.",
      "Do not send any more money or pay anyone claiming they can recover funds.",
      "Contact your bank through its official app or the number on your card to freeze or protect access.",
      "Save transaction reference/UTR, time, and screenshots after calling 1930."
    ],
    verify_safely: [
      "Open your bank's official app yourself or call the helpline printed on your debit/credit card.",
      "Report on the official National Cyber Crime Reporting Portal (cybercrime.gov.in)."
    ],
    reporting_routes: [
      {
        id: "cybercrime_1930",
        title: "National Cyber Crime Helpline 1930 & Portal",
        description: "Call 1930 immediately for financial cyber-fraud and file a complaint on the official portal.",
        url: "https://cybercrime.gov.in/",
        phone: "1930"
      }
    ],
    limitations: [
      "PAUSE cannot guarantee recovery of funds and never recommends paid recovery agents.",
      "PAUSE advises you on safety steps; it does not contact your bank or file complaints for you."
    ]
  };

  let activeScenarioHint = "other";

  function showScreen(screenName) {
    homeSection.classList.toggle("hidden", screenName !== "home");
    analyzingSection.classList.toggle("hidden", screenName !== "analyzing");
    resultsSection.classList.toggle("hidden", screenName !== "results");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function clearChildren(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function showStatus(text) {
    statusBanner.textContent = text;
    statusBanner.classList.remove("hidden");
  }

  function hideStatus() {
    statusBanner.textContent = "";
    statusBanner.classList.add("hidden");
  }

  function renderLiveProgress(activeIndex) {
    const labels = [
      "Masking OTPs, phone numbers & personal IDs",
      "Scanning for manipulation & coercion tactics",
      "Reasoning on your scenario with Gemini AI",
      "Verifying safety rules & next steps"
    ];
    clearChildren(liveStepsList);
    labels.forEach((label, idx) => {
      const li = document.createElement("li");
      li.className = "live-step-item";
      if (idx < activeIndex) {
        li.classList.add("live-step-done");
        li.textContent = "Done — " + label;
      } else if (idx === activeIndex) {
        li.classList.add("live-step-active");
        li.textContent = "Working — " + label;
      } else {
        li.textContent = "Next — " + label;
      }
      liveStepsList.appendChild(li);
    });
  }

  function updateCharCount() {
    const len = messageEl.value.length;
    charCountEl.textContent = len.toLocaleString("en-US") + " / 4,000 characters";
  }

  function inferScenarioFromText(text) {
    const lower = text.toLowerCase();
    if (lower.includes("video call") || lower.includes("skype") || lower.includes("whatsapp video")) {
      return "video_call";
    }
    if (lower.includes("call") || lower.includes("caller") || lower.includes("phone")) {
      return "active_call";
    }
    if (lower.includes("sms") || lower.includes("text") || lower.includes("email") || lower.includes("message")) {
      return "message";
    }
    return activeScenarioHint || "other";
  }

  function collectPayload(analyseText, quickMode) {
    if (quickMode === "pause") {
      return {
        scenario: "active_call",
        message_text: "",
        selected_signals: ["on_call_now"],
        active_pressure: true,
        money_already_sent: false,
        data_already_shared: false,
        analyse_text: false
      };
    }
    if (quickMode === "loss") {
      return {
        scenario: "active_call",
        message_text: "",
        selected_signals: [],
        active_pressure: true,
        money_already_sent: true,
        data_already_shared: false,
        analyse_text: false
      };
    }
    const text = messageEl.value.trim();
    return {
      scenario: inferScenarioFromText(text),
      message_text: text,
      selected_signals: [],
      active_pressure: !analyseText,
      money_already_sent: chkMoneySent.checked,
      data_already_shared: chkDataShared.checked,
      analyse_text: analyseText
    };
  }

  function renderResult(data, isTranslation) {
    lastRendered = data;
    if (!isTranslation) {
      lastEnglishResult = data;
      if (selectLang) {
        selectLang.value = "en";
      }
    }
    copyFeedback.textContent = "";

    const level = RISK_LABELS[data.risk_level] ? data.risk_level : "high";
    riskBadge.className = "risk-badge risk-" + level;
    riskBadge.textContent = RISK_LABELS[level];

    if (scenarioPill) {
      scenarioPill.textContent = data.scenario_label || "Hook-stage pressure check";
    }

    const modelStatus = data.model_status || "skipped";
    if (aiModeBadge) {
      if (modelStatus === "used") {
        aiModeBadge.textContent = "Powered by Gemini AI";
      } else if (modelStatus === "unavailable") {
        aiModeBadge.textContent = "Safety Rule Engine";
      } else {
        aiModeBadge.textContent = "Instant AI Safety Mode";
      }
    }

    resultsHeadline.textContent = data.headline || "Pause before you act";
    resultsSummary.textContent = data.plain_summary || "";

    if (reasoningCard && reasoningText) {
      if (data.ai_reasoning) {
        reasoningText.textContent = data.ai_reasoning;
        reasoningCard.classList.remove("hidden");
      } else {
        reasoningText.textContent = "";
        reasoningCard.classList.add("hidden");
      }
    }

    if (agentTracePanel) {
      agentTracePanel.classList.toggle("hidden", modelStatus === "skipped");
    }

    if (agentTraceList) {
      clearChildren(agentTraceList);
      const steps =
        Array.isArray(data.agent_steps) && data.agent_steps.length > 0
          ? data.agent_steps
          : [
              "Privacy Protection: Masked any OTP, PIN, phone number, or ID patterns.",
              "Pattern Detection: Evaluated manipulation tactics; locked '" + level + "' risk level.",
              modelStatus === "used"
                ? "AI Reasoning (Gemini): Analysed your scenario and generated case reasoning."
                : "AI Reasoning: Bypassed for instant zero-wait emergency guidance.",
              "Safety Verification: Verified quotes and removed unapproved URLs/phones.",
              "Action Plan: Selected tailored verification and reporting steps."
            ];
      steps.forEach((stepText) => {
        const li = document.createElement("li");
        li.textContent = stepText;
        agentTraceList.appendChild(li);
      });
    }

    // 1. Do this now
    clearChildren(listDoNow);
    (data.do_now || []).forEach((item) => {
      const li = document.createElement("li");
      li.textContent = item;
      listDoNow.appendChild(li);
    });

    // 2. Why this is concerning
    clearChildren(signalsContainer);
    const signals = data.signals || [];
    const hasReasoning = Boolean(data.ai_reasoning);
    if (signals.length === 0 && !hasReasoning) {
      blockSignals.classList.add("hidden");
    } else {
      blockSignals.classList.remove("hidden");
      signals.forEach((sig) => {
        const card = document.createElement("article");
        card.className = "signal-item";

        const title = document.createElement("p");
        title.className = "signal-title";
        title.textContent = sig.label;

        const evidence = document.createElement("p");
        evidence.className = "signal-evidence";
        if (sig.evidence_source === "quoted_text") {
          evidence.textContent = 'Quoted from their words: "' + sig.evidence + '"';
        } else {
          evidence.textContent = sig.evidence;
        }

        const why = document.createElement("p");
        why.className = "signal-why";
        why.textContent = "Why it matters: " + sig.why_it_matters;

        const action = document.createElement("p");
        action.className = "signal-action";
        action.textContent = "Do this: " + sig.protective_action;

        card.appendChild(title);
        card.appendChild(evidence);
        card.appendChild(why);
        card.appendChild(action);
        signalsContainer.appendChild(card);
      });
    }

    // 3. Verify safely
    clearChildren(listVerify);
    (data.verify_safely || []).forEach((step) => {
      const li = document.createElement("li");
      li.textContent = step;
      listVerify.appendChild(li);
    });

    // 4. Get help
    clearChildren(routesContainer);
    const routes = data.reporting_routes || [];
    if (routes.length === 0) {
      blockRoutes.classList.add("hidden");
    } else {
      blockRoutes.classList.remove("hidden");
      routes.forEach((route) => {
        const card = document.createElement("div");
        card.className = "route-item";

        const title = document.createElement("p");
        title.className = "route-title";
        title.textContent = route.title;

        const desc = document.createElement("p");
        desc.className = "route-desc";
        desc.textContent = route.description;

        card.appendChild(title);
        card.appendChild(desc);

        if (route.url && route.url.startsWith("https://")) {
          const link = document.createElement("a");
          link.className = "route-link";
          link.href = route.url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          link.textContent = route.url;
          card.appendChild(link);
        }

        routesContainer.appendChild(card);
      });
    }

    // 5. Limitations
    clearChildren(listLimits);
    (data.limitations || []).forEach((lim) => {
      const li = document.createElement("li");
      li.textContent = lim;
      listLimits.appendChild(li);
    });

    showScreen("results");
  }

  async function submitAssessment(analyseText, quickMode) {
    if (inFlight) {
      return;
    }

    const payload = collectPayload(analyseText, quickMode);

    if (analyseText && payload.message_text.length === 0 && !payload.money_already_sent && !payload.data_already_shared) {
      showStatus("Paste what they said above (or pick a sample scenario), or tap 'Help me pause' for instant steps.");
      messageEl.focus();
      return;
    }

    if (payload.money_already_sent || payload.data_already_shared) {
      hideStatus();
      renderResult(IMMEDIATE_LOSS_CARD, false);
    } else if (!analyseText) {
      hideStatus();
      renderResult(IMMEDIATE_SAFE_CARD, false);
    } else {
      hideStatus();
      renderLiveProgress(0);
      showScreen("analyzing");
    }

    inFlight = true;
    btnSubmitCheck.disabled = true;
    btnHelpPause.disabled = true;

    let stepTimer1 = null;
    let stepTimer2 = null;
    let stepTimer3 = null;
    if (analyseText && payload.message_text.length > 0 && !payload.money_already_sent && !payload.data_already_shared) {
      stepTimer1 = setTimeout(() => { if (inFlight) renderLiveProgress(1); }, 300);
      stepTimer2 = setTimeout(() => { if (inFlight) renderLiveProgress(2); }, 700);
      stepTimer3 = setTimeout(() => { if (inFlight) renderLiveProgress(3); }, 2200);
    }

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 40000);

    try {
      const response = await fetch("/api/assess", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify(payload),
        signal: controller.signal
      });

      const body = await response.json();
      if (response.ok) {
        hideStatus();
        renderResult(body, false);
      } else {
        if (body && body.do_now) {
          renderResult(body, false);
        } else {
          showScreen("home");
        }
        showStatus(
          (body && body.detail) ||
            "The checker could not complete right now. Use the immediate safety steps shown below."
        );
      }
    } catch (_err) {
      renderResult(IMMEDIATE_SAFE_CARD, false);
      showStatus(
        "Network check timed out or is offline. Do not follow the caller's instructions — use the safety steps shown below."
      );
    } finally {
      clearTimeout(stepTimer1);
      clearTimeout(stepTimer2);
      clearTimeout(stepTimer3);
      clearTimeout(timeoutId);
      inFlight = false;
      btnSubmitCheck.disabled = false;
      btnHelpPause.disabled = false;
    }
  }

  function resetAll() {
    form.reset();
    activeScenarioHint = "other";
    updateCharCount();
    hideStatus();
    copyFeedback.textContent = "";
    lastRendered = null;
    lastEnglishResult = null;
    if (selectLang) {
      selectLang.value = "en";
    }
    showScreen("home");
    messageEl.focus();
  }

  async function translateGuidance() {
    if (!lastEnglishResult || inFlight) return;
    const target = selectLang ? selectLang.value : "en";
    if (target === "en") {
      hideStatus();
      renderResult(lastEnglishResult, true);
      return;
    }

    inFlight = true;
    btnTranslate.disabled = true;
    showStatus("Translating guidance…");

    const reqBody = {
      target_language: target,
      headline: lastEnglishResult.headline || "Pause before you act",
      plain_summary: lastEnglishResult.plain_summary || "",
      do_now: lastEnglishResult.do_now || [],
      verify_safely: lastEnglishResult.verify_safely || [],
      limitations: lastEnglishResult.limitations || [],
      signals: (lastEnglishResult.signals || []).map((s) => ({
        label: s.label,
        why_it_matters: s.why_it_matters,
        protective_action: s.protective_action
      }))
    };

    try {
      const response = await fetch("/api/translate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify(reqBody)
      });
      const body = await response.json();
      if (response.ok && body.translation_status === "used") {
        hideStatus();
        const mergedSignals = (lastEnglishResult.signals || []).map((orig, idx) => {
          const tr = (body.signals || [])[idx];
          if (!tr) return orig;
          return {
            ...orig,
            label: tr.label,
            why_it_matters: tr.why_it_matters,
            protective_action: tr.protective_action
          };
        });
        renderResult(
          {
            ...lastEnglishResult,
            headline: body.headline,
            plain_summary: body.plain_summary,
            do_now: body.do_now,
            verify_safely: body.verify_safely,
            limitations: body.limitations,
            signals: mergedSignals
          },
          true
        );
      } else {
        showStatus(
          (body && body.detail) ||
            "Translation is unavailable right now. English safety guidance remains below."
        );
      }
    } catch (_err) {
      showStatus("Translation request failed. English safety guidance remains below.");
    } finally {
      inFlight = false;
      btnTranslate.disabled = false;
    }
  }

  btnHelpPause.addEventListener("click", () => {
    submitAssessment(false, "pause");
  });

  btnMoneySentNow.addEventListener("click", () => {
    submitAssessment(false, "loss");
  });

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submitAssessment(true, null);
  });

  messageEl.addEventListener("input", updateCharCount);

  document.querySelectorAll(".btn-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const sample = SAMPLES[chip.dataset.sample];
      if (!sample) return;
      activeScenarioHint = sample.scenario;
      chkMoneySent.checked = false;
      chkDataShared.checked = false;
      messageEl.value = sample.text;
      updateCharCount();
      hideStatus();
    });
  });

  btnStartAgain.addEventListener("click", resetAll);

  if (btnTranslate) {
    btnTranslate.addEventListener("click", translateGuidance);
  }

  btnShareSummary.addEventListener("click", async () => {
    if (!lastRendered) return;
    const lines = [
      "PAUSE AI Check Summary",
      "Pattern: " + (lastRendered.scenario_label || ""),
      "Status: " + (RISK_LABELS[lastRendered.risk_level] || lastRendered.risk_level),
      lastRendered.ai_reasoning || lastRendered.plain_summary || "",
      "",
      "Do this now:",
      ...(lastRendered.do_now || []).map((step) => "- " + step),
      "",
      "Verify safely:",
      ...(lastRendered.verify_safely || []).map((step) => "- " + step)
    ];
    const summaryText = lines.join("\n");
    try {
      await navigator.clipboard.writeText(summaryText);
      copyFeedback.textContent = "Copied a privacy-safe summary. Share it only with someone you trust.";
    } catch (_err) {
      copyFeedback.textContent = "Could not copy automatically. You can read these steps aloud or write them down.";
    }
  });

  updateCharCount();
})();
