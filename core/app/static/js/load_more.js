// "Load more" sotto le liste dei consigli (partials/recommendations.html): i film arrivano tutti
// insieme dall'AI, qui se ne mostrano page_size alla volta. Senza JavaScript si vedono tutti

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

for (const list of document.querySelectorAll("[data-load-more]")) {
  const size = Number(list.dataset.loadMore);
  const cards = [...list.querySelectorAll(".movie-card")];
  const more = list.querySelector("[data-more]");
  const count = list.querySelector("[data-count]");
  let shown = 0;

  // Mostra i prossimi film (i nuovi entrano sfumando) e aggiorna "Showing x of y";
  // finiti i film, "Load more" sparisce e resta "Back to top". Restituisce la prima scheda nuova
  function showNext(animate) {
    const next = cards.slice(shown, shown + size);
    for (const card of next) {
      card.hidden = false;
      if (animate) card.classList.add("revealed");
    }
    shown += next.length;
    count.textContent = `Showing ${shown} of ${cards.length}`;
    more.hidden = shown >= cards.length;
    return next[0];
  }

  cards.forEach((card) => (card.hidden = true));
  showNext(false);

  // Da tastiera si continua dalla prima scheda nuova
  more.addEventListener("click", () => showNext(true).querySelector("summary").focus());
}

// "Back to top": un'ancora al titolo della lista; con JavaScript ci si arriva scorrendo dolcemente
// (subito per chi ha chiesto meno movimento) e l'indirizzo non si riempie di #results
document.addEventListener("click", (event) => {
  const link = event.target.closest("[data-top]");
  const target = link && document.querySelector(link.getAttribute("href"));
  if (!target) return;
  event.preventDefault();
  target.scrollIntoView({ behavior: reduceMotion.matches ? "auto" : "smooth" });
});
