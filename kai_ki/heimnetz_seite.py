"""Die Chat-Seite im Browser (Chat im Heimnetz, ab 0.1.34) — nach dem Klick-Dummy, Ansichten „Im Browser: Anmelden“ und „Im Browser:
Chat“: Anmeldung (Benutzer + Kennwort, „angemeldet bleiben 30 Tage“), links „Chats“ mit „+ Chat“, „Chats suchen“ und je Chat rechts
⋯ mit „Umbenennen“ und „Löschen“ (Rückfrage auf der Seite; 0.1.37 — wie in der App, ersetzt „Gespräch löschen“ oben) und „Abmelden“,
rechts der Chat (Frage als Sprechblase, Antwort beim Schreiben, darunter „Vorlesen“ — nur wenn in der App eingeschaltet, Satz für Satz:
der nächste Satz wird geholt, während der vorige spielt — und die Dauer), unten das Eingabefeld. Mit HTTPS zusätzlich der Mikrofon-Knopf
(erkannt auf dem Mac). Am Handy klappt die Gesprächsliste ein.
Eine Seite, alles eingebettet (kein Nachladen von außen; Content-Security-Policy mit Nonce). Farben = die von KAI aus aussehen.py,
hell und dunkel nach dem Gerät."""

FARB_NAMEN = ("bg", "leiste", "flaeche", "flaeche2", "flaeche3", "linie", "linie_stark", "text", "leise", "blass", "primaer",
              "primaer_hover", "primaer_text", "primaer_weich", "gruen", "rot", "gelb", "blau")


def _farben_css() -> tuple[str, str]:
    from .aussehen import FARBEN                    # EINE Stelle für die Farben (KAI)
    hell = ";".join(f"--{n.replace('_', '-')}:{FARBEN['hell'][n]}" for n in FARB_NAMEN)
    dunkel = ";".join(f"--{n.replace('_', '-')}:{FARBEN['dunkel'][n]}" for n in FARB_NAMEN)
    return hell, dunkel


SEITE = r"""<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<title>KAI KI · Chat im Heimnetz</title>
<style>
:root{__HELL__;--schrift:-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
@media (prefers-color-scheme: dark){:root{__DUNKEL__}}
*{box-sizing:border-box}
html,body{height:100%;margin:0;overflow:hidden}
body{background:var(--bg);color:var(--text);font:14px/1.5 var(--schrift);-webkit-text-size-adjust:100%}
button{font:inherit;color:inherit}
input[type=checkbox]{accent-color:var(--primaer);width:16px;height:16px}
[hidden]{display:none!important}
.klein{font-size:12px;color:var(--leise)}
.knopf{border:1px solid var(--linie-stark);background:var(--flaeche);border-radius:8px;padding:7px 14px;cursor:pointer;font-weight:500}
.knopf:hover{background:var(--flaeche2)}
.knopf.prim{background:var(--primaer);border-color:var(--primaer);color:var(--primaer-text);font-weight:600}
.knopf.prim:hover{background:var(--primaer-hover)}
.knopf:disabled{opacity:.55;cursor:not-allowed}
.fehler{color:var(--rot);font-size:13px;margin:10px 0 0}
/* Anmelden */
#anmelden{min-height:100%;display:grid;place-items:center;padding:24px 16px}
.login{width:min(340px,100%);background:var(--flaeche);border:1px solid var(--linie);border-radius:14px;padding:26px}
.login h1{margin:0 0 4px;font-size:20px}
.login label.feldname{display:block;font-size:12px;color:var(--leise);margin:14px 0 4px}
.login input[type=text],.login input[type=password]{width:100%;border:1px solid var(--linie-stark);border-radius:8px;padding:9px 10px;background:var(--flaeche);color:var(--text);font:inherit;font-size:16px}
.login input:focus,textarea:focus{outline:none;border-color:var(--primaer)}
.login .gross{width:100%;margin-top:18px;padding:10px 14px;font-size:14px}
.bleiben{display:flex;gap:8px;align-items:center;margin:12px 0 0;font-size:12px;color:var(--leise)}
/* Chat */
#chat{height:100%;height:100dvh;display:grid;grid-template-columns:230px minmax(0,1fr)}
.liste{background:var(--leiste);border-right:1px solid var(--linie);padding:14px 10px;display:flex;flex-direction:column;min-height:0}
.liste .marke{font-size:15px;font-weight:700;padding:0 10px 10px}
.liste .knopf.prim{width:100%;margin-bottom:10px}
.eintraege{overflow-y:auto;flex:1;min-height:0}
.liste .kopfzeile{display:flex;align-items:center;justify-content:space-between;padding:2px 4px 6px 10px}
.liste .kopfzeile .klein{font-weight:600;text-transform:none}
.liste .kopfzeile .knopf{width:auto;margin:0;padding:4px 10px}
.suche{width:100%;border:1px solid var(--linie-stark);border-radius:8px;padding:6px 10px;background:var(--flaeche);color:var(--text);font:inherit;margin:0 0 8px}
.suche:focus{outline:none;border-color:var(--primaer)}
.zeile{position:relative;display:flex;align-items:center;border-radius:8px}
.zeile:hover,.zeile.offen{background:var(--flaeche2)}
.zeile.an{background:var(--flaeche3)}
.eintrag{display:block;flex:1;min-width:0;text-align:left;border:0;background:none;padding:7px 4px 7px 10px;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.zeile.an .eintrag{font-weight:600}
.mehr{border:0;background:none;cursor:pointer;color:var(--leise);padding:4px 8px;border-radius:6px;font-size:16px;line-height:1;opacity:0}
.zeile:hover .mehr,.zeile.an .mehr,.zeile.offen .mehr,.mehr:focus-visible{opacity:1}
@media (hover:none){.mehr{opacity:1}}
.mehr:hover{background:var(--flaeche3)}
.menue{position:absolute;right:4px;top:100%;z-index:6;background:var(--flaeche);border:1px solid var(--linie-stark);border-radius:8px;box-shadow:0 6px 24px rgba(0,0,0,.18);padding:4px;min-width:150px}
.menue button{display:block;width:100%;text-align:left;border:0;background:none;padding:7px 10px;border-radius:6px;cursor:pointer}
.menue button:hover{background:var(--flaeche2)}
.menue .rot{color:var(--rot)}
.umbenennen{flex:1;min-width:0;border:1px solid var(--primaer);border-radius:6px;padding:5px 8px;margin:2px;background:var(--flaeche);color:var(--text);font:inherit}
.liste .fuss{padding:14px 10px 0}
.liste .fuss a{color:var(--primaer);cursor:pointer}
.haupt{display:flex;flex-direction:column;min-height:0;padding:18px 28px 0}
.kopf{display:flex;gap:10px;align-items:flex-start}
.kopf .titel{font-size:16px;font-weight:700;overflow-wrap:anywhere}
.kopf .mitte{flex:1;min-width:0}
/* Rückfrage als Fenster in der Mitte (Peter 09.12.: oben über dem Chat verschwand sie bei langen Chats) — Hintergrund abgedunkelt */
.bestaetigen{position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);z-index:20;width:min(420px,calc(100vw - 32px));display:flex;flex-wrap:wrap;gap:10px;align-items:center;
  background:var(--flaeche);border:1px solid var(--rot);color:var(--text);border-radius:12px;padding:16px;box-shadow:0 0 0 100vmax rgba(0,0,0,.4),0 8px 30px rgba(0,0,0,.3)}
.bestaetigen span{flex:1 1 100%;font-weight:600}
.knopf.rot{color:var(--rot);border-color:var(--rot)}
#menue{display:none}
.verlauf{flex:1;overflow-y:auto;min-height:0;padding:4px 2px 12px}
.leer{margin-top:16vh;text-align:center}
.leer h2{font-size:24px;font-weight:600;margin:0 0 6px}
.frage{margin:18px 0 10px auto;background:var(--primaer-weich);border-radius:16px 16px 4px 16px;padding:10px 14px;max-width:min(70%,620px);width:fit-content;white-space:pre-wrap;overflow-wrap:anywhere}
.antwort{line-height:1.55;overflow-wrap:anywhere;max-width:820px}
.antwort p{margin:6px 0}.antwort ol,.antwort ul{margin:6px 0;padding-left:22px}
.antwort pre{background:var(--flaeche2);border-radius:8px;padding:10px;overflow-x:auto}
.antwort code{font-family:ui-monospace,Menlo,monospace;font-size:12.5px}
.antwort table{border-collapse:collapse;margin:8px 0}.antwort td,.antwort th{border:1px solid var(--linie);padding:4px 8px;text-align:left}
.antwort h3,.antwort h4{margin:10px 0 4px;font-size:15px}
.antwort a{color:var(--primaer)}
.cursor{display:inline-block;width:.5em;color:var(--leise)}
.antwortfuss{display:flex;gap:14px;align-items:center;color:var(--leise);font-size:12px;margin:8px 0 6px}
.vor{display:inline-flex;gap:5px;align-items:center;color:var(--primaer);font-weight:600;cursor:pointer;border:0;background:none;padding:0;font-size:12px}
.vor svg,.rund svg{width:15px;height:15px;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.eingabe{margin:0 0 6px;border:1px solid var(--linie-stark);background:var(--flaeche);border-radius:22px;display:flex;align-items:flex-end;gap:8px;padding:6px 8px 6px 14px}
.eingabe:focus-within{border-color:var(--primaer)}
.eingabe textarea{flex:1;border:0;background:transparent;resize:none;font:inherit;font-size:15px;color:var(--text);padding:7px 0;max-height:9em;min-height:1.5em;outline:none}
.rund{width:34px;height:34px;border-radius:50%;display:grid;place-items:center;background:var(--flaeche2);border:0;cursor:pointer;color:var(--leise);flex:0 0 auto}
.rund.senden{background:var(--primaer);color:var(--primaer-text)}
.rund.senden:disabled{background:var(--primaer-weich);color:var(--blass);cursor:default}
.rund.aufnahme{background:var(--rot);color:var(--flaeche)}
.hinweis{min-height:1.4em;margin:0 6px 12px;font-size:12px;color:var(--leise)}
.hinweis.rot{color:var(--rot)}
@media (max-width:700px){
  #chat{grid-template-columns:1fr}
  .liste{position:fixed;inset:0 25% 0 0;z-index:5;transform:translateX(-102%);visibility:hidden;transition:transform .2s,visibility .2s}
  #chat.offen .liste{transform:none;visibility:visible;box-shadow:0 0 40px rgba(0,0,0,.25)}
  .haupt{padding:12px max(12px,env(safe-area-inset-right)) 0 max(12px,env(safe-area-inset-left))}
  #menue{display:grid}
  .frage{max-width:85%}
  .eingabe{margin-bottom:max(6px,env(safe-area-inset-bottom))}
}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
</style></head>
<body>
<main id="anmelden" hidden>
  <form class="login" id="login-form" autocomplete="on">
    <h1>KAI KI</h1>
    <div class="klein" id="login-unter">Chat im Heimnetz</div>
    <div id="zugang-zeile"><label class="feldname" for="zugang">Benutzer</label><input type="text" id="zugang" name="username" autocomplete="username" autocapitalize="none" spellcheck="false"></div>
    <label class="feldname" for="kennwort">Kennwort</label><input type="password" id="kennwort" name="password" autocomplete="current-password">
    <button class="knopf prim gross" type="submit" id="anmelden-knopf">Anmelden</button>
    <label class="bleiben"><input type="checkbox" id="bleiben" checked> Angemeldet bleiben auf diesem Gerät: 30 Tage.</label>
    <p class="fehler" id="login-fehler" hidden></p>
  </form>
</main>
<div id="chat" hidden>
  <aside class="liste" id="liste">
    <div class="marke">KAI KI</div>
    <div class="kopfzeile"><span class="klein">Chats</span><button class="knopf prim" type="button" id="neu">+ Chat</button></div>
    <input class="suche" type="search" id="suche" placeholder="Chats suchen" aria-label="Chats suchen" autocomplete="off">
    <nav class="eintraege" id="eintraege" aria-label="Chats"></nav>
    <p class="klein fuss" id="fuss"></p>
  </aside>
  <section class="haupt">
    <div class="kopf">
      <button class="rund" id="menue" type="button" aria-label="Chats"><svg viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>
      <div class="mitte"><div class="titel" id="titel">Neuer Chat</div><div class="klein" id="rechnet"></div></div>
    </div>
    <div class="bestaetigen" id="loeschen-frage" role="alertdialog" aria-labelledby="loeschen-text" hidden>
      <span id="loeschen-text">Chat löschen? Das lässt sich nicht rückgängig machen.</span>
      <button class="knopf rot" type="button" id="loeschen-ja">Löschen</button>
      <button class="knopf" type="button" id="loeschen-nein">Abbrechen</button>
    </div>
    <div class="verlauf" id="verlauf" aria-live="polite"></div>
    <div class="eingabe">
      <textarea id="frage" rows="1" placeholder="Frage stellen …" aria-label="Frage"></textarea>
      <button class="rund" id="mikro" type="button" aria-label="Frage sprechen" hidden><svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg></button>
      <button class="rund senden" id="senden" type="button" aria-label="Senden" disabled><svg viewBox="0 0 24 24"><path d="M12 19V5M6 11l6-6 6 6"/></svg></button>
    </div>
    <p class="hinweis" id="hinweis"></p>
  </section>
</div>
<script nonce="__NONCE__">
(function () {
  'use strict'
  var $ = function (s) { return document.querySelector(s) }
  var LAUTSPRECHER = '<svg viewBox="0 0 24 24"><path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7"/></svg>'
  var STOPP = '<svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>'
  var PFEIL = '<svg viewBox="0 0 24 24"><path d="M12 19V5M6 11l6-6 6 6"/></svg>'
  var stand = null, gid = null, nachrichten = [], laufend = null, ton = null, tonNr = null, tonAbbruch = null, aufnahme = null
  var liste = [], loeschId = null, menueOffen = null, umbenenneId = null, suchTakt = null

  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c] }) }
  function zeile(t) {
    return t.replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/__([^_]+)__/g, '<b>$1</b>')
      .replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, '$1<i>$2</i>')
      .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
  }
  // kleines, sicheres Markdown: erst alles maskieren, dann Absätze, Listen, Tabellen, Überschriften, Code
  function md(text) {
    var teile = esc(text || '').split(/```/), aus = ''
    teile.forEach(function (t, i) {
      if (i % 2) { aus += '<pre><code>' + t.replace(/^[a-z]*\n/, '') + '</code></pre>'; return }
      var z = t.split('\n'), liste = null, tabelle = [], absatz = []
      function absatzZu() { if (absatz.length) { aus += '<p>' + zeile(absatz.join('<br>')) + '</p>'; absatz = [] } }
      function listeZu() { if (liste) { aus += '</' + liste + '>'; liste = null } }
      function tabelleZu() {
        if (!tabelle.length) return
        var zeilen = tabelle.filter(function (r) { return !/^\|?\s*:?-{2,}/.test(r) })
        aus += '<table>' + zeilen.map(function (r, j) {
          var c = r.replace(/^\||\|$/g, '').split('|').map(function (x) { return zeile(x.trim()) })
          var tag = j === 0 ? 'th' : 'td'
          return '<tr>' + c.map(function (x) { return '<' + tag + '>' + x + '</' + tag + '>' }).join('') + '</tr>'
        }).join('') + '</table>'
        tabelle = []
      }
      z.forEach(function (l) {
        var m
        if (/^\s*\|/.test(l)) { absatzZu(); listeZu(); tabelle.push(l.trim()); return }
        tabelleZu()
        if ((m = l.match(/^\s*(#{1,4})\s+(.*)$/))) { absatzZu(); listeZu(); aus += '<h4>' + zeile(m[2]) + '</h4>'; return }
        if ((m = l.match(/^\s*[-*•]\s+(.*)$/))) { absatzZu(); if (liste !== 'ul') { listeZu(); aus += '<ul>'; liste = 'ul' } aus += '<li>' + zeile(m[1]) + '</li>'; return }
        if ((m = l.match(/^\s*\d+[.)]\s+(.*)$/))) { absatzZu(); if (liste !== 'ol') { listeZu(); aus += '<ol>'; liste = 'ol' } aus += '<li>' + zeile(m[1]) + '</li>'; return }
        if (!l.trim()) { absatzZu(); listeZu(); return }
        listeZu(); absatz.push(l)
      })
      absatzZu(); listeZu(); tabelleZu()
    })
    return aus
  }

  function api(pfad, opt) {
    opt = opt || {}
    opt.headers = Object.assign({ 'X-KAI-KI': '1' }, opt.headers || {})
    opt.credentials = 'same-origin'
    return fetch(pfad, opt).then(function (r) {
      if (r.status === 401 && pfad !== '/api/anmelden') { zeigeAnmelden(); throw new Error('Bitte anmelden.') }
      return r
    })
  }
  function hinweis(t, rot) { var h = $('#hinweis'); h.textContent = t || ''; h.classList.toggle('rot', !!rot) }

  // ---------- Anmelden ----------
  function zeigeAnmelden() {
    $('#chat').hidden = true; $('#anmelden').hidden = false
    $('#login-unter').textContent = 'Chat im Heimnetz · rechnet auf ' + (stand ? stand.rechner : 'dem Mac')
    setTimeout(function () { $('#zugang').focus() }, 0)
  }
  $('#login-form').addEventListener('submit', function (e) {
    e.preventDefault()
    var f = $('#login-fehler'); f.hidden = true; $('#anmelden-knopf').disabled = true
    api('/api/anmelden', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ zugang: $('#zugang').value, kennwort: $('#kennwort').value, bleiben: $('#bleiben').checked }) })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d } }) })
      .then(function (x) {
        $('#anmelden-knopf').disabled = false
        if (!x.ok) { f.textContent = x.d.fehler || 'Anmelden ging nicht.'; f.hidden = false; return }
        $('#kennwort').value = ''; laden()
      }).catch(function (err) { $('#anmelden-knopf').disabled = false; f.textContent = err.message; f.hidden = false })
  })

  // ---------- Chat ----------
  function zeigeChat() {
    $('#anmelden').hidden = true; $('#chat').hidden = false
    $('#mikro').hidden = !stand.mikro
    var fuss = $('#fuss')
    if (stand.anmeldung === 'ohne') fuss.textContent = 'Ohne Anmeldung — für alle im WLAN.'
    else { fuss.innerHTML = 'Angemeldet als <b>' + esc(stand.name) + '</b> · <a id="abmelden" role="button" tabindex="0">Abmelden</a>'
      $('#abmelden').addEventListener('click', abmelden) }
    if (!stand.mikro && !$('#hinweis').textContent) hinweis('Sprechen: Diktieren des Geräts nutzen (Mikrofon auf der Tastatur).')
    $('#rechnet').textContent = 'Rechnet auf: ' + stand.rechner + ' · ' + stand.quelle
    listeLaden(); zeichnen()
  }
  function abmelden() { api('/api/abmelden', { method: 'POST' }).then(function () { gid = null; nachrichten = []; laden() }) }
  // ---------- Chats: Liste, Suche, ⋯ mit Umbenennen und Löschen (0.1.37, wie in der App) ----------
  function listeLaden() {
    var q = $('#suche').value.trim()
    api('/api/gespraeche' + (q ? '?q=' + encodeURIComponent(q) : '')).then(function (r) { return r.json() }).then(function (d) {
      liste = d.gespraeche || []; listeZeichnen()
    }).catch(function () {})
  }
  function listeZeichnen() {
    var box = $('#eintraege'); box.innerHTML = ''
    if (!liste.length) { var p = document.createElement('p'); p.className = 'klein'; p.style.padding = '4px 10px'
      p.textContent = $('#suche').value.trim() ? 'Nichts gefunden.' : 'Noch keine Chats — sie erscheinen hier nach der ersten Antwort.'; box.appendChild(p); return }
    liste.forEach(function (g) {
      var z = document.createElement('div'); z.className = 'zeile' + (g.id === gid ? ' an' : '') + (g.id === menueOffen ? ' offen' : '')
      if (g.id === umbenenneId) {
        var f = document.createElement('input'); f.className = 'umbenennen'; f.value = g.titel; f.setAttribute('aria-label', 'Neuer Name')
        f.addEventListener('keydown', function (e) {
          if (e.key === 'Enter') { e.preventDefault(); umbenennen(g.id, f.value) }
          else if (e.key === 'Escape') { umbenenneId = null; listeZeichnen() }
        })
        f.addEventListener('blur', function () { if (umbenenneId === g.id) umbenennen(g.id, f.value) })
        z.appendChild(f); box.appendChild(z); setTimeout(function () { f.focus(); f.select() }, 0); return
      }
      var b = document.createElement('button'); b.type = 'button'; b.className = 'eintrag'
      b.textContent = g.titel; b.title = g.titel
      b.addEventListener('click', function () { oeffnen(g.id) })
      var m = document.createElement('button'); m.type = 'button'; m.className = 'mehr'; m.textContent = '⋯'
      m.setAttribute('aria-label', 'Mehr zu „' + g.titel + '“'); m.setAttribute('aria-haspopup', 'menu'); m.setAttribute('aria-expanded', g.id === menueOffen ? 'true' : 'false')
      m.addEventListener('click', function (e) { e.stopPropagation(); menueOffen = menueOffen === g.id ? null : g.id; listeZeichnen() })
      z.appendChild(b); z.appendChild(m)
      if (g.id === menueOffen) {
        var menu = document.createElement('div'); menu.className = 'menue'; menu.setAttribute('role', 'menu')
        var u = document.createElement('button'); u.type = 'button'; u.setAttribute('role', 'menuitem'); u.textContent = 'Umbenennen'
        u.addEventListener('click', function (e) { e.stopPropagation(); menueOffen = null; umbenenneId = g.id; listeZeichnen() })
        var l = document.createElement('button'); l.type = 'button'; l.setAttribute('role', 'menuitem'); l.className = 'rot'; l.textContent = 'Löschen'
        l.addEventListener('click', function (e) { e.stopPropagation(); menueOffen = null; listeZeichnen(); loeschenFrage(g) })
        menu.appendChild(u); menu.appendChild(l); z.appendChild(menu)
      }
      box.appendChild(z)
    })
  }
  document.addEventListener('click', function () { if (menueOffen) { menueOffen = null; listeZeichnen() } })
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && menueOffen) { menueOffen = null; listeZeichnen() } })
  $('#suche').addEventListener('input', function () { clearTimeout(suchTakt); suchTakt = setTimeout(listeLaden, 200) })
  function umbenennen(id, titel) {
    titel = (titel || '').trim(); umbenenneId = null
    if (!titel) return listeZeichnen()
    api('/api/gespraeche/' + encodeURIComponent(id) + '/umbenennen', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ titel: titel }) })
      .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.fehler || 'Umbenennen ging nicht.'); return d }) })
      .then(function (d) { if (id === gid) $('#titel').textContent = d.titel; listeLaden() })
      .catch(function (err) { hinweis(err.message, true); listeLaden() })
  }
  function oeffnen(id) {
    if (laufend) return hinweis('Erst die laufende Antwort abwarten oder stoppen.')
    api('/api/gespraeche/' + encodeURIComponent(id)).then(function (r) { return r.json() }).then(function (g) {
      tonAus(); gid = g.id; nachrichten = g.nachrichten || []; $('#titel').textContent = g.titel || 'Chat'
      $('#chat').classList.remove('offen'); loeschenFrage(false); zeichnen(); listeLaden()
    }).catch(function () {})
  }
  $('#neu').addEventListener('click', function () {
    if (laufend) return hinweis('Erst die laufende Antwort abwarten oder stoppen.')
    gid = null; nachrichten = []; $('#titel').textContent = 'Neuer Chat'; $('#chat').classList.remove('offen'); loeschenFrage(false); zeichnen(); listeLaden(); $('#frage').focus()
  })
  // ---------- Chat löschen (über ⋯ in der Liste; Rückfrage auf der Seite, kein Browser-Dialog) ----------
  function loeschenFrage(g) {
    if (g && laufend && g.id === gid) return hinweis('Erst die laufende Antwort abwarten oder stoppen.')
    loeschId = g ? g.id : null
    $('#loeschen-frage').hidden = !g
    if (g) { $('#chat').classList.remove('offen'); $('#loeschen-text').textContent = 'Chat „' + g.titel + '“ löschen? Das lässt sich nicht rückgängig machen.'; $('#loeschen-nein').focus() }
  }
  $('#loeschen-nein').addEventListener('click', function () { loeschenFrage(null) })
  $('#loeschen-ja').addEventListener('click', function () {
    var id = loeschId
    if (!id) return loeschenFrage(null)
    $('#loeschen-ja').disabled = true
    api('/api/gespraeche/' + encodeURIComponent(id) + '/loeschen', { method: 'POST' })
      .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.fehler || 'Löschen ging nicht.') }) })
      .then(function () {
        if (id === gid) { tonAus(); gid = null; nachrichten = []; $('#titel').textContent = 'Neuer Chat' }
        loeschenFrage(null); hinweis('Chat gelöscht.'); zeichnen(); listeLaden()
      })
      .catch(function (err) { hinweis(err.message, true) })
      .then(function () { $('#loeschen-ja').disabled = false })
  })
  $('#menue').addEventListener('click', function () { $('#chat').classList.toggle('offen') })

  function dauerText(s) { return s == null ? '' : (s < 60 ? Math.round(s) + ' s' : Math.round(s / 60) + ' min') }
  function zeichnen(laufText) {
    var v = $('#verlauf'), unten = v.scrollHeight - v.scrollTop - v.clientHeight < 40
    if (!nachrichten.length && laufText == null) {
      v.innerHTML = '<div class="leer"><h2>Wie kann ich helfen?</h2><p class="klein">Rechnet auf ' + esc(stand.rechner) + ' — nichts verlässt das Heimnetz.</p></div>'
      return
    }
    var html = ''
    nachrichten.forEach(function (m, i) {
      if (m.role === 'user') html += '<div class="frage">' + esc(m.content) + '</div>'
      else {
        var an = tonNr === i
        html += '<div class="antwort">' + md(m.content) + '</div><div class="antwortfuss">' + (stand.vorlesen ? '<button class="vor" type="button" data-nr="' + i + '">' +
          (an ? STOPP + '<span>wird gesprochen …</span>' : LAUTSPRECHER + '<span>Vorlesen</span>') + '</button>' : '') +
          (m.dauer_s != null ? '<span>' + esc((m.modell ? m.modell + ' · ' : '') + dauerText(m.dauer_s)) + '</span>' : '') + '</div>'
      }
    })
    if (laufText != null) html += '<div class="antwort">' + (laufText ? md(laufText + ' ▍') : '<span class="cursor">▍</span>') + '</div>'
    v.innerHTML = html
    if (unten || laufText != null) v.scrollTop = v.scrollHeight
  }
  $('#verlauf').addEventListener('click', function (e) { var b = e.target.closest('.vor'); if (b) vorlesen(+b.dataset.nr) })

  // ---------- Fragen ----------
  var feld = $('#frage')
  function hoehe() { feld.style.height = 'auto'; feld.style.height = Math.min(feld.scrollHeight, 160) + 'px'; $('#senden').disabled = !laufend && !feld.value.trim() }
  feld.addEventListener('input', hoehe)
  feld.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !('ontouchstart' in window)) { e.preventDefault(); senden() } })
  $('#senden').addEventListener('click', function () { if (laufend) laufend.abort(); else senden() })
  function sendenKnopf(stopp) { var b = $('#senden'); b.innerHTML = stopp ? STOPP : PFEIL; b.setAttribute('aria-label', stopp ? 'Antwort stoppen' : 'Senden'); b.disabled = !stopp && !feld.value.trim() }

  function senden() {
    var text = feld.value.trim()
    if (!text || laufend) return
    feld.value = ''; hoehe(); hinweis('')
    nachrichten.push({ role: 'user', content: text })
    var antwort = '', abbruch = new AbortController(); laufend = abbruch; sendenKnopf(true); zeichnen('')
    var takt = null
    function neuZeichnen() { if (!takt) takt = requestAnimationFrame(function () { takt = null; zeichnen(antwort) }) }
    api('/api/fragen', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ gid: gid, text: text }), signal: abbruch.signal })
      .then(function (r) {
        if (!r.ok) return r.json().then(function (d) { throw new Error(d.fehler || 'Fehler ' + r.status) })
        var leser = r.body.getReader(), dec = new TextDecoder(), puffer = ''
        function lesen() {
          return leser.read().then(function (x) {
            if (x.done) return
            puffer += dec.decode(x.value, { stream: true })
            var stuecke = puffer.split('\n\n'); puffer = stuecke.pop()
            stuecke.forEach(function (s) {
              if (s.indexOf('data: ') !== 0) return
              var d; try { d = JSON.parse(s.slice(6)) } catch (e) { return }
              if (d.art === 'start') { gid = d.gid; $('#titel').textContent = d.titel; listeLaden() }
              else if (d.art === 'wartet' || d.art === 'hinweis') hinweis(d.text)
              else if (d.art === 'stueck') { if ($('#hinweis').textContent) hinweis(''); antwort += d.t; neuZeichnen() }
              else if (d.art === 'fehler') hinweis('Fehler: ' + d.text, true)
              else if (d.art === 'fertig') {
                if (antwort.trim()) nachrichten.push({ role: 'assistant', content: antwort.trim(), dauer_s: d.dauer_s, modell: d.modell })
                if (d.titel) $('#titel').textContent = d.titel
              }
            })
            return lesen()
          })
        }
        return lesen()
      })
      .catch(function (err) {
        if (err.name === 'AbortError') { if (antwort.trim()) nachrichten.push({ role: 'assistant', content: antwort.trim() + ' …' }); hinweis('Gestoppt.') }
        else hinweis(err.message, true)
      })
      .then(function () { if (takt) cancelAnimationFrame(takt); laufend = null; sendenKnopf(false); zeichnen(); listeLaden(); feld.focus() })
  }

  // ---------- Vorlesen (feste Stimme, Ton vom Mac) ----------
  // Satz für Satz (0.1.37): Teil 0 holen und spielen; den nächsten Teil holt die Seite schon, während der vorige spielt. Anhalten bricht
  // die Anfrage ab und verwirft, was noch nicht gespielt ist.
  function tonAus() {
    if (tonAbbruch) { tonAbbruch.abort(); tonAbbruch = null }
    if (ton) { ton.pause(); URL.revokeObjectURL(ton.src); ton = null }
    tonNr = null
  }
  function vorlesen(nr) {
    if (tonNr === nr) { tonAus(); zeichnen(); return }
    tonAus(); tonNr = nr; zeichnen()
    var abbruch = new AbortController(); tonAbbruch = abbruch
    var g = gid, teile = null, naechster = null
    function holen(i) {
      return api('/api/vorlesen', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ gid: g, nr: nr, teil: i }), signal: abbruch.signal })
        .then(function (r) {
          if (!r.ok) return r.json().then(function (d) { throw new Error(d.fehler || 'Vorlesen ging nicht.') })
          teile = +(r.headers.get('X-Teile') || 1); return r.blob()
        })
    }
    function fertig() { if (tonNr === nr) { tonAus(); zeichnen() } }
    function spielen(i, b) {
      if (tonNr !== nr || abbruch.signal.aborted) return
      if (i + 1 < teile) { naechster = holen(i + 1); naechster.catch(function () {}) } else naechster = null
      if (ton) URL.revokeObjectURL(ton.src)
      ton = new Audio(URL.createObjectURL(b))
      ton.addEventListener('ended', function () {
        if (tonNr !== nr) return
        if (!naechster) return fertig()
        naechster.then(function (b2) { spielen(i + 1, b2) }).catch(fehler)
      })
      ton.play().catch(fehler)
    }
    function fehler(err) { if (err && err.name !== 'AbortError') { hinweis(err.message, true); fertig() } }
    holen(0).then(function (b) { spielen(0, b) }).catch(fehler)
  }

  // ---------- Mikrofon (nur mit HTTPS) — Ton wird auf dem Mac erkannt (Whisper) ----------
  function wav(samples, rate) {
    var n = samples.length, buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf)
    function s(o, t) { for (var i = 0; i < t.length; i++) v.setUint8(o + i, t.charCodeAt(i)) }
    s(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); s(8, 'WAVE'); s(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true)
    v.setUint16(22, 1, true); v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true)
    s(36, 'data'); v.setUint32(40, n * 2, true)
    for (var i = 0; i < n; i++) { var x = Math.max(-1, Math.min(1, samples[i])); v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7fff, true) }
    return new Uint8Array(buf)
  }
  function zuWav(blob) {
    var AC = window.AudioContext || window.webkitAudioContext
    return blob.arrayBuffer().then(function (roh) {
      var ctx = new AC()
      return new Promise(function (ok, err) { var p = ctx.decodeAudioData(roh, ok, err); if (p && p.then) p.then(ok, err) })
        .finally(function () { if (ctx.close) ctx.close() })
    }).then(function (audio) {
      var rate = 16000, off
      try { off = new OfflineAudioContext(1, Math.max(1, Math.ceil(audio.duration * rate)), rate) } catch (e) { rate = audio.sampleRate; off = new OfflineAudioContext(1, audio.length, rate) }
      var q = off.createBufferSource(); q.buffer = audio; q.connect(off.destination); q.start()
      return off.startRendering().then(function (g) { return wav(g.getChannelData(0), rate) })
    })
  }
  $('#mikro').addEventListener('click', function () {
    var knopf = $('#mikro')
    if (aufnahme) {
      var a = aufnahme; aufnahme = null; knopf.classList.remove('aufnahme'); hinweis('erkenne Sprache …')
      a.rec.addEventListener('stop', function () {
        a.stream.getTracks().forEach(function (t) { t.stop() })
        zuWav(new Blob(a.teile, { type: a.rec.mimeType || 'audio/webm' }))
          .then(function (daten) { return api('/api/hoeren', { method: 'POST', headers: { 'Content-Type': 'audio/wav' }, body: daten }) })
          .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.fehler || 'Erkennen ging nicht.'); return d }) })
          .then(function (d) { hinweis(''); feld.value = (feld.value.trim() ? feld.value.trim() + ' ' : '') + (d.text || '').trim(); hoehe(); feld.focus() })
          .catch(function (err) { hinweis(err.message, true) })
      })
      a.rec.stop(); return
    }
    navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } }).then(function (stream) {
      var rec = new MediaRecorder(stream), teile = []
      rec.addEventListener('dataavailable', function (e) { if (e.data && e.data.size) teile.push(e.data) })
      rec.start(250); aufnahme = { rec: rec, stream: stream, teile: teile }
      knopf.classList.add('aufnahme'); hinweis('Aufnahme läuft — fertig gesprochen? Noch einmal auf das Mikrofon tippen.')
    }).catch(function (e) { hinweis(e && e.name === 'NotAllowedError' ? 'Das Mikrofon ist nicht freigegeben — im Browser erlauben.' : 'Aufnahme nicht möglich.', true) })
  })

  function laden() {
    fetch('/api/stand', { credentials: 'same-origin' }).then(function (r) { return r.json() }).then(function (d) {
      stand = d
      if (!d.angemeldet && d.anmeldung !== 'ohne') zeigeAnmelden(); else zeigeChat()
    }).catch(function () { document.body.textContent = 'KAI KI ist nicht erreichbar.' })
  }
  laden()
})()
</script>
</body></html>
"""


def seite(nonce: str) -> str:
    hell, dunkel = _farben_css()
    return SEITE.replace("__NONCE__", nonce).replace("__HELL__", hell).replace("__DUNKEL__", dunkel)


EINRICHTEN = r"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark"><title>KAI KI · Einrichten</title>
<style>
:root{__HELL__}@media (prefers-color-scheme: dark){:root{__DUNKEL__}}
body{background:var(--bg);color:var(--text);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;margin:0;padding:24px 16px}
.karte{max-width:560px;margin:0 auto;background:var(--flaeche);border:1px solid var(--linie);border-radius:14px;padding:22px 24px}
h1{font-size:20px;margin:0 0 4px}h2{font-size:15px;margin:18px 0 6px}.klein{font-size:13px;color:var(--leise)}
ol{padding-left:20px;margin:6px 0}li{margin:4px 0}
a.knopf{display:inline-block;background:var(--primaer);color:var(--primaer-text);border-radius:8px;padding:9px 16px;text-decoration:none;font-weight:600;margin:4px 0}
a{color:var(--primaer)}code{font-family:ui-monospace,Menlo,monospace;font-size:13px;overflow-wrap:anywhere}
</style></head><body><div class="karte">
<h1>KAI KI · Chat im Heimnetz einrichten</h1>
<p class="klein">Die Chat-Seite auf __RECHNER__ ist verschlüsselt (HTTPS) — mit einem eigenen Zertifikat dieses Macs. Damit das Gerät ihr
vertraut (und das Mikrofon geht), einmal das Zertifikat übernehmen.</p>
<h2>iPhone / iPad</h2>
<ol><li><a class="knopf" href="/profil.mobileconfig">Profil laden</a> — „Zulassen“ tippen.</li>
<li>Einstellungen → „Profil geladen“ → Installieren.</li>
<li>Einstellungen → Allgemein → Info → Zertifikatsvertrauenseinstellungen → „KAI KI Heimnetz“ einschalten.</li>
<li>Chat öffnen: <a href="__ZIEL__"><code>__ZIEL__</code></a></li></ol>
<h2>Mac / Windows / Android</h2>
<ol><li><a href="/zertifikat.cer">Zertifikat laden</a> und öffnen — Mac: in der Schlüsselbundverwaltung „Immer vertrauen“; Windows:
„Vertrauenswürdige Stammzertifizierungsstellen“; Android: Einstellungen → Sicherheit → Zertifikat installieren (CA).</li>
<li>Oder einfach die Warnung im Browser einmal bestätigen (dann geht das Mikrofon je nach Browser nicht).</li>
<li>Chat öffnen: <a href="__ZIEL__"><code>__ZIEL__</code></a></li></ol>
<p class="klein">Das Zertifikat gilt nur für Namen auf „.local“ und Adressen im eigenen Netz — fremde Seiten kann es nicht bestätigen.</p>
</div></body></html>
"""


def einrichten_seite(ziel: str, rechner: str) -> str:
    import html
    hell, dunkel = _farben_css()
    return (EINRICHTEN.replace("__HELL__", hell).replace("__DUNKEL__", dunkel).replace("__ZIEL__", html.escape(ziel))
            .replace("__RECHNER__", html.escape(rechner)))
