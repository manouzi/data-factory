/* Data Factory — comportements communs des pages du portail (sans dépendance, lisible hors ligne).
 * 1. Niveaux de lecture (Directeur / Apprenant / Architecte), cumulatifs, mémorisés dans le navigateur.
 * 2. Sommaire automatique dans la marge, avec suivi de la section lue.
 * 3. Glossaire au survol : les termes de glossaire.html sont repérés dans le texte (première occurrence).
 *    Nécessite un serveur (http) ; en file:// le navigateur interdit la lecture : la page reste intacte.
 * Ne touche ni aux clics des figures ni aux ancres #t-… du glossaire. */
(function () {
  "use strict";
  var ORDRE = ["directeur", "apprenant", "architecte"];
  var NOMS = { directeur: "Directeur", apprenant: "Apprenant", architecte: "Architecte" };
  var root = document.documentElement;

  function lire() { try { return localStorage.getItem("df.niveau"); } catch (e) { return null; } }
  function ecrire(v) { try { localStorage.setItem("df.niveau", v); } catch (e) { /* stockage indisponible */ } }

  // ---------------------------------------------------------------- 1. niveaux
  function initNiveaux() {
    var nav = document.querySelector(".doc-niveaux");
    var sections = Array.prototype.slice.call(document.querySelectorAll(".niveau[data-niveau]"));
    if (!nav && !sections.length) return;
    var niveau = lire();
    if (ORDRE.indexOf(niveau) < 0) niveau = "apprenant";
    // repères « contenu masqué » devant chaque section masquable
    sections.forEach(function (sec) {
      var b = document.createElement("button");
      b.type = "button"; b.className = "niveau-masque"; b.hidden = true;
      b.addEventListener("click", function () { appliquer(sec.getAttribute("data-niveau")); sec.scrollIntoView({ block: "start" }); });
      sec.parentNode.insertBefore(b, sec);
      sec._repere = b;
    });
    if (nav && !nav.querySelector(".niveau-aide")) {
      var aide = document.createElement("span");
      aide.className = "niveau-aide";
      aide.textContent = "Les niveaux s'additionnent : Architecte montre tout.";
      nav.appendChild(aide);
    }
    if (nav) nav.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-niveau]");
      if (b) appliquer(b.getAttribute("data-niveau"));
    });
    function appliquer(v) {
      niveau = v; ecrire(v); root.setAttribute("data-niveau", v);
      var rang = ORDRE.indexOf(v);
      if (nav) Array.prototype.forEach.call(nav.querySelectorAll("button[data-niveau]"), function (b) {
        b.setAttribute("aria-pressed", String(b.getAttribute("data-niveau") === v));
      });
      sections.forEach(function (sec) {
        var n = sec.getAttribute("data-niveau"), cache = ORDRE.indexOf(n) > rang;
        var titre = sec.querySelector("h2, h3");
        sec._repere.hidden = !cache;
        sec._repere.textContent = "▸ Section « " + NOMS[n] + " » masquée" + (titre ? " : " + titre.textContent : "") + " — afficher";
      });
      document.dispatchEvent(new CustomEvent("df:niveau", { detail: v }));
    }
    appliquer(niveau);
  }

  // ---------------------------------------------------------------- 2. sommaire
  function slug(t) {
    return t.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60);
  }
  function initSommaire() {
    var body = document.querySelector(".doc-body");
    if (!body || document.querySelector(".doc-sommaire") || document.body.classList.contains("portail")) return;
    var titres = Array.prototype.slice.call(body.querySelectorAll("h2, h3")).filter(function (t) {
      return !t.closest(".encadre, .schema, figure, .transfert, article.terme, .etape-detail, .indisponible");
    });
    if (titres.filter(function (t) { return t.tagName === "H2"; }).length < 3) return;
    var nav = document.createElement("nav");
    nav.className = "doc-sommaire"; nav.setAttribute("aria-label", "Sommaire");
    var p = document.createElement("p"); p.textContent = "Sommaire"; nav.appendChild(p);
    var ol = document.createElement("ol"); nav.appendChild(ol);
    var liens = [];
    titres.forEach(function (t) {
      if (t.tagName === "H3" && titres.length > 18) return; // sommaire court : seulement les grandes parties
      if (!t.id) { var base = slug(t.textContent) || "section", id = base, k = 2; while (document.getElementById(id)) id = base + "-" + k++; t.id = id; }
      var li = document.createElement("li"); li.className = t.tagName.toLowerCase();
      var a = document.createElement("a"); a.href = "#" + t.id; var copie = t.cloneNode(true);
      Array.prototype.forEach.call(copie.querySelectorAll(".statut, .glossaire-terme"), function (x) { if (x.classList.contains("statut")) x.remove(); });
      a.textContent = copie.textContent.replace(/\s+/g, " ").trim();
      li.appendChild(a); ol.appendChild(li); liens.push({ t: t, a: a, li: li });
    });
    var ancre = document.querySelector(".doc-niveaux") || document.querySelector(".doc-header");
    if (ancre) ancre.parentNode.insertBefore(nav, ancre.nextSibling); else document.body.insertBefore(nav, body);
    function visibles() { liens.forEach(function (l) { l.li.hidden = !l.t.offsetParent; }); }
    document.addEventListener("df:niveau", visibles); visibles();
    if ("IntersectionObserver" in window) {
      var actif = null;
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (en) {
          if (en.isIntersecting) {
            if (actif) actif.removeAttribute("aria-current");
            var l = liens.filter(function (x) { return x.t === en.target; })[0];
            if (l) { l.a.setAttribute("aria-current", "true"); actif = l.a; }
          }
        });
      }, { rootMargin: "0px 0px -70% 0px" });
      liens.forEach(function (l) { io.observe(l.t); });
    }
  }

  // ---------------------------------------------------------------- 3. glossaire au survol
  function baseGlossaire() {
    var s = document.querySelector('script[src$="portal.js"]');
    if (!s) return null;
    return new URL("../portal/glossaire.html", s.src).href;
  }
  function initGlossaire() {
    var body = document.querySelector(".doc-body");
    if (!body || /glossaire\.html$/.test(location.pathname) || location.protocol === "file:") return;
    var url = baseGlossaire(); if (!url || !window.fetch) return;
    fetch(url).then(function (r) { return r.ok ? r.text() : ""; }).then(function (html) {
      if (!html) return;
      var doc = new DOMParser().parseFromString(html, "text/html");
      var termes = [];
      Array.prototype.forEach.call(doc.querySelectorAll("article.terme[data-terme]"), function (art) {
        var def = art.querySelector(".def");
        var nom = art.getAttribute("data-terme");
        var variantes = [nom.replace(/\s*\(.*\)\s*/, "")];
        var par = /\(([^)]+)\)/.exec(nom); if (par && par[1].length > 3) variantes.push(par[1]);
        variantes.forEach(function (v) {
          if (v.length >= 4) termes.push({ v: v, nom: nom, def: def ? def.textContent : "", id: art.id });
        });
      });
      termes.sort(function (a, b) { return b.v.length - a.v.length; });
      marquer(body, termes, url);
    }).catch(function () { /* hors ligne : rien */ });
  }
  function echapper(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
  function marquer(body, termes, url) {
    var vus = {}, total = 0, MAX = 30;
    var walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT, {
      acceptNode: function (n) {
        var p = n.parentNode;
        if (!p || p.closest("a, code, pre, h1, h2, h3, h4, button, svg, figure, .glossaire-terme, .schema, table, .doc-sommaire")) return NodeFilter.FILTER_REJECT;
        return n.nodeValue.trim().length > 3 ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
      },
    });
    var noeuds = []; while (walker.nextNode()) noeuds.push(walker.currentNode);
    noeuds.forEach(function (n) {
      if (total >= MAX) return;
      for (var i = 0; i < termes.length; i++) {
        var t = termes[i]; if (vus[t.id]) continue;
        var re = new RegExp("(^|[^\\p{L}])(" + echapper(t.v) + ")(?=$|[^\\p{L}])", "iu");
        var m = re.exec(n.nodeValue); if (!m) continue;
        var debut = m.index + m[1].length, fin = debut + m[2].length;
        var apres = n.splitText(debut); apres.splitText(fin - debut);
        var span = document.createElement("span");
        span.className = "glossaire-terme"; span.tabIndex = 0;
        span.setAttribute("data-def", t.def); span.setAttribute("data-nom", t.nom); span.setAttribute("data-href", url + "#" + t.id);
        span.textContent = apres.nodeValue; apres.parentNode.replaceChild(span, apres);
        vus[t.id] = true; total++;
        return; // un terme par nœud de texte : simple et sûr
      }
    });
    var bulle = null;
    function montrer(el) {
      cacher();
      bulle = document.createElement("div"); bulle.className = "glossaire-bulle"; bulle.setAttribute("role", "tooltip");
      var st = document.createElement("strong"); st.textContent = el.getAttribute("data-nom"); bulle.appendChild(st);
      bulle.appendChild(document.createTextNode(el.getAttribute("data-def") + " "));
      var a = document.createElement("a"); a.href = el.getAttribute("data-href"); a.textContent = "Glossaire →"; bulle.appendChild(a);
      document.body.appendChild(bulle);
      var r = el.getBoundingClientRect();
      bulle.style.left = Math.max(8, Math.min(window.scrollX + r.left, window.scrollX + document.documentElement.clientWidth - 340)) + "px";
      bulle.style.top = (window.scrollY + r.bottom + 6) + "px";
      bulle.addEventListener("mouseleave", cacher);
    }
    function cacher() { if (bulle) { bulle.remove(); bulle = null; } }
    body.addEventListener("mouseover", function (e) { var t = e.target.closest && e.target.closest(".glossaire-terme"); if (t) montrer(t); });
    body.addEventListener("focusin", function (e) { var t = e.target.closest && e.target.closest(".glossaire-terme"); if (t) montrer(t); });
    body.addEventListener("mouseout", function (e) {
      var t = e.target.closest && e.target.closest(".glossaire-terme");
      if (t && !(e.relatedTarget && bulle && bulle.contains(e.relatedTarget))) setTimeout(function () { if (bulle && !bulle.matches(":hover")) cacher(); }, 250);
    });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") cacher(); });
  }

  function init() { initNiveaux(); initSommaire(); initGlossaire(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
