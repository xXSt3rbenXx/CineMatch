// Form del quiz di "Feeling lucky": benvenuto, una domanda alla volta, poi il riepilogo con tutte le risposte.
// Senza JavaScript i passi si vedono tutti insieme e il form funziona lo stesso

const quiz = document.querySelector("[data-quiz]");

if (quiz) {
  const steps = [...quiz.querySelectorAll(".quiz-step")];  // benvenuto, 4 domande, riepilogo
  const last = steps.length - 1;
  const questions = steps.length - 2;
  const back = quiz.querySelector("[data-back]");
  const next = quiz.querySelector("[data-next]");
  const submit = quiz.querySelector("[data-submit]");
  const progress = quiz.querySelector("[data-progress]");
  const review = quiz.querySelector("[data-review]");
  let current = 0;
  let editing = false;  // true se si è arrivati alla domanda con la matita del riepilogo

  // ---------- Menu che compaiono uno dopo l'altro ----------

  // Mostra solo le voci di un menu che rispettano keep; se quella scelta sparisce, il menu torna su "Any"
  function filterOptions(select, keep) {
    for (const option of select.options) {
      const visible = option.value === "" || keep(option.value);
      option.hidden = !visible;
      option.disabled = !visible;
    }
    if (select.selectedOptions[0].disabled) select.value = "";
  }

  // Il secondo menu compare solo dopo aver scelto qualcosa nel primo; se il primo torna su "Any",
  // il secondo si azzera e sparisce sfumando (all'apertura della pagina invece sparisce subito)
  function linkSelects(first, second, keep) {
    const field = second.closest("label");
    const update = (animate) => {
      filterOptions(second, (value) => keep(value, first.value));
      if (first.value) {
        field.classList.remove("leaving");
        field.hidden = false;
        return;
      }
      second.value = "";
      if (!animate || field.hidden) {
        field.hidden = true;
        return;
      }
      // I 250 ms coincidono con l'animazione di .leaving in recommend.css
      field.classList.add("leaving");
      setTimeout(() => {
        if (first.value) return;  // nel frattempo è stato scelto di nuovo qualcosa
        field.hidden = true;
        field.classList.remove("leaving");
      }, 250);
    };
    first.addEventListener("change", () => update(true));
    update(false);
  }

  // Secondo genere: tutti tranne quello già scelto
  const [genre1, genre2] = quiz.querySelectorAll('select[name="genres"]');
  linkSelects(genre1, genre2, (value, chosen) => value !== chosen);

  // "To": il decennio di "From" e quelli dopo (i valori di "To" sono l'ultimo anno del decennio, es. 1999)
  const yearFrom = quiz.querySelector('select[name="year_min"]');
  const yearTo = quiz.querySelector('select[name="year_max"]');
  linkSelects(yearFrom, yearTo, (value, from) => Number(value) >= Number(from));

  // ---------- Riepilogo ----------

  // Testo della voce scelta in un menu; "" se è rimasto su "Any"
  const selectedText = (select) => (select.value ? select.selectedOptions[0].textContent : "");

  // Etichetta della scheda scelta (tono o durata); "" se nessuna
  const checkedLabel = (name) => {
    const input = quiz.querySelector(`input[name="${name}"]:checked`);
    return input ? input.closest("label").querySelector(".choice-label").textContent : "";
  };

  // La risposta di ogni domanda, come la legge l'utente nel riepilogo
  const answers = {
    tone: () => checkedLabel("tone"),
    genres: () => {
      const chosen = [...quiz.querySelectorAll('select[name="genres"]')].map(selectedText).filter(Boolean);
      return [...new Set(chosen)].join(" & ") || "Any genre";
    },
    years: () => {
      const [first, second] = quiz.querySelectorAll('[data-step="years"] select');
      let [from, to] = [selectedText(first), selectedText(second)];
      // Decenni invertiti: il server li scambia, quindi li scambiamo anche qui
      if (from && to && Number(first.value) > Number(second.value)) [from, to] = [to, from];
      if (from && to) return from === to ? `The ${from}` : `${from} – ${to}`;
      if (from) return `From the ${from}`;
      if (to) return `Up to the ${to}`;
      return "Any era";
    },
    // Per la durata conta il numero ("Up to 2 hours"), non il titolo della scheda ("Standard")
    runtime: () => {
      const input = quiz.querySelector('input[name="max_runtime"]:checked');
      return input && input.value ? input.closest("label").querySelector(".choice-description").textContent : "Any length";
    },
  };

  // Per ogni domanda: il testo, la risposta e "Edit" per tornarci
  function fillReview() {
    review.replaceChildren();
    steps.forEach((step, n) => {
      if (!(step.dataset.step in answers)) return;  // benvenuto e riepilogo non sono domande

      const question = document.createElement("dt");
      question.textContent = step.querySelector(".quiz-question").textContent;

      const answer = document.createElement("dd");
      const text = document.createElement("span");
      text.textContent = answers[step.dataset.step]();
      // La matita riporta alla domanda; "Done" poi torna subito qui (vedi show)
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "review-edit";
      edit.title = "Edit";
      edit.setAttribute("aria-label", "Edit: " + question.textContent);
      edit.append(quiz.querySelector("[data-edit-icon]").content.cloneNode(true));
      edit.addEventListener("click", () => {
        editing = true;
        show(n);
      });
      answer.append(text, edit);

      review.append(question, answer);
    });
  }

  // ---------- Passi ----------

  // Mostra il passo n. Il nuovo passo entra da destra andando avanti e da sinistra tornando indietro
  function show(n) {
    const backwards = n < current;
    current = n;
    steps.forEach((step, i) => {
      step.classList.toggle("current", i === n);
      step.classList.toggle("from-left", i === n && backwards);
    });

    // Arrivati dalla matita: niente "Back", e "Done" riporta direttamente al riepilogo
    if (n === last) editing = false;
    back.hidden = n === 0 || editing;
    // Sulla domanda del tono "Next" (o "Done") compare solo quando un tono è scelto
    next.hidden = n === last || (steps[n].dataset.step === "tone" && !toneChosen());
    next.textContent = n === 0 ? "Let's start" : editing ? "Done" : "Next";
    submit.hidden = n !== last;

    // Niente contatore sul benvenuto
    progress.hidden = n === 0;
    progress.textContent = n === last ? "Your answers" : `Question ${n} of ${questions}`;
    if (n === last) fillReview();
  }

  // Il tono è obbligatorio: senza, "Next" non c'è; il controllo resta anche per Invio
  const toneChosen = () => quiz.querySelector('input[name="tone"]:checked') !== null;

  function stepIsValid() {
    const required = steps[current].querySelector("[required]");
    return !required || required.checkValidity();
  }

  // Scelto un tono, compare "Next" (o "Done")
  quiz.addEventListener("change", (event) => {
    if (event.target.name === "tone") next.hidden = false;
  });

  next.addEventListener("click", () => {
    if (stepIsValid()) show(editing ? last : current + 1);
  });
  back.addEventListener("click", () => show(current - 1));

  // Invio con Enter prima del riepilogo: si va al passo successivo invece di inviare.
  // Dal riepilogo l'indirizzo lo costruiamo noi, solo con le risposte date:
  // /feeling-lucky?tone=musical invece di ...&genres=&genres=&year_min=... (per il server è uguale)
  quiz.addEventListener("submit", (event) => {
    event.preventDefault();
    if (current !== last) {
      next.click();
      return;
    }
    const params = new URLSearchParams();
    for (const [name, value] of new FormData(quiz)) {
      if (value) params.append(name, value);
    }
    window.location.href = quiz.action + "?" + params;
  });

  // Si parte dal benvenuto, oppure dal passo indicato in data-start (riepilogo o tono dimenticato)
  // Il controllo lo facciamo noi: niente fumetto del browser (senza JavaScript invece resta)
  quiz.noValidate = true;
  quiz.classList.add("wizard");
  const start = steps.findIndex((step) => step.dataset.step === quiz.dataset.start);
  show(start > 0 ? start : 0);
}
