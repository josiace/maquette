/*
 * Élite — interactions légères (JS vanilla, aucune bibliothèque).
 * Respecte prefers-reduced-motion : tous les effets sont désactivés,
 * le bouton de confirmation classique reste alors visible.
 */
(function () {
  "use strict";
  var reduit = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---- Intro ÉLITE : une seule fois par session, ignorable au clic ---- */
  var intro = document.querySelector("[data-intro]");
  if (intro) {
    var dejaVue = false;
    try { dejaVue = window.sessionStorage.getItem("elite_intro_vue") === "1"; } catch (e) { dejaVue = true; }
    if (dejaVue || reduit) {
      intro.remove();
    } else {
      intro.classList.add("visible");
      try { window.sessionStorage.setItem("elite_intro_vue", "1"); } catch (e) { /* session privée */ }
      var fermer = function () {
        intro.classList.add("fermee");
        intro.classList.remove("visible");
        window.setTimeout(function () { intro.remove(); }, 450);
        document.removeEventListener("click", fermer);
        window.removeEventListener("keydown", fermer);
      };
      window.setTimeout(fermer, 2500);
      document.addEventListener("click", fermer);
      window.addEventListener("keydown", fermer);
    }
  }

  /* ---- Compte à rebours jusqu'à la clôture ---- */
  var echeance = document.querySelector("[data-deadline]");
  var cadran = echeance ? echeance.querySelector("[data-cadran]") : null;
  if (cadran && echeance) {
    var cible = new Date(echeance.getAttribute("data-deadline")).getTime();
    var chiffresPrecedents = [];
    var afficher = function () {
      var reste = Math.max(0, Math.floor((cible - Date.now()) / 1000));
      var h = String(Math.floor(reste / 3600)).padStart(2, "0");
      var m = String(Math.floor((reste % 3600) / 60)).padStart(2, "0");
      var s = String(reste % 60).padStart(2, "0");
      var chiffres = (h + m + s).split("");
      var html = "";
      chiffres.forEach(function (c, i) {
        var separe = i > 0 && i % 2 === 0 ? "<span class='cadran-sep'>:</span>" : "";
        var classe = reduit || chiffresPrecedents[i] === c ? "" : " class='bascule'";
        html += separe + "<span" + classe + ">" + c + "</span>";
      });
      cadran.innerHTML = html;
      chiffresPrecedents = chiffres;
    };
    afficher();
    window.setInterval(afficher, 1000);
  }

  /* ---- Connexion : tremblement du champ en erreur ---- */
  var carteVip = document.querySelector("[data-cartevip]");
  if (carteVip && carteVip.hasAttribute("data-erreur") && !reduit) {
    carteVip.classList.add("tremble");
    carteVip.querySelectorAll("input").forEach(function (champ) {
      if (champ.value === "") { champ.classList.add("erreur"); }
    });
  }

  /* ---- Appui long (1 s) pour confirmer le vote ---- */
  var formulaire = document.querySelector("[data-vote-form]");
  var boutonClassique = document.querySelector("[data-bouton-classique]");
  if (formulaire && boutonClassique && !reduit && "PointerEvent" in window) {
    var boutonAppui = document.createElement("button");
    boutonAppui.type = "button";
    boutonAppui.className = "bouton-appui";
    boutonAppui.setAttribute("aria-label", "Confirmer : appui long d'une seconde");
    boutonAppui.innerHTML = "<span class='appui-rempli'></span><span class='appui-libelle'>Maintenir</span>";

    var minuterie = null;
    var demarrer = function (e) {
      if (e.cancelable) { e.preventDefault(); }
      clearTimeout(minuterie);
      boutonAppui.classList.add("remplir");
      minuterie = window.setTimeout(function () { formulaire.submit(); }, 1000);
    };
    var annuler = function () {
      clearTimeout(minuterie);
      boutonAppui.classList.remove("remplir");
    };

    boutonAppui.addEventListener("pointerdown", demarrer);
    ["pointerup", "pointerleave", "pointercancel"].forEach(function (ev) {
      boutonAppui.addEventListener(ev, annuler);
    });
    /* Repli clavier : maintenir Espace ou Entrée pendant une seconde. */
    boutonAppui.addEventListener("keydown", function (e) {
      if ((e.key === " " || e.key === "Enter") && !e.repeat) { demarrer(e); }
    });
    boutonAppui.addEventListener("keyup", function (e) {
      if (e.key === " " || e.key === "Enter") { annuler(); }
    });

    boutonClassique.insertAdjacentElement("afterend", boutonAppui);
    boutonClassique.hidden = true;
  }

  /* ---- Résultats : pourcentages animés (comptage) ---- */
  document.querySelectorAll("[data-pourcent]").forEach(function (element) {
    var cible = parseFloat(element.getAttribute("data-pourcent")) || 0;
    if (reduit || isNaN(cible)) { return; }
    var debut = null;
    var duree = 600;
    var animer = function (horodatage) {
      if (!debut) { debut = horodatage; }
      var avance = Math.min(1, (horodatage - debut) / duree);
      element.textContent = (cible * avance).toFixed(1).replace(".", ",") + " %";
      if (avance < 1) { window.requestAnimationFrame(animer); }
    };
    window.requestAnimationFrame(animer);
  });
})();
