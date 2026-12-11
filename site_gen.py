"""
Generator strony AleOdlot (statyczny HTML w folderze docs/ -> GitHub Pages).

Wywoływany z bot.py po każdym sprawdzeniu cen. Używa danych z history.json:
  history["latest"]     - najnowsza cena dla każdej trasy i miesiąca
  history["deals_log"]  - ostatnie okazje (alerty)
  cfg["lists"]          - zestawienia (wydarzenia, miesiące, długość wyjazdu)
"""

import html
import json
import os
import shutil
import statistics
import unicodedata
from datetime import date, datetime
from pathlib import Path

SITE_NAME = "AleOdlot"
GOOGLE_VERIFICATION = "THs09c2bbUbBMa-8AyE8FT9cJ39s3ZrCQjrfMbVqlZM"
TAGLINE = "Tanie loty z Polski i okolic – codziennie sprawdzamy ceny za Ciebie"

FROM_PHRASE = {
    "WAW": "z Warszawy", "KRK": "z Krakowa", "GDN": "z Gdańska", "WRO": "z Wrocławia",
    "KTW": "z Katowic", "POZ": "z Poznania", "PRG": "z Pragi", "BER": "z Berlina",
    "RZE": "z Rzeszowa", "SZZ": "ze Szczecina", "LCJ": "z Łodzi", "LUZ": "z Lublina",
    "BZG": "z Bydgoszczy", "VIE": "z Wiednia", "BUD": "z Budapesztu",
}
TO_PHRASE = {
    "BKK": "do Bangkoku", "HKT": "na Phuket", "SGN": "do Ho Chi Minh", "HAN": "do Hanoi",
    "DPS": "na Bali", "TYO": "do Tokio", "SEL": "do Seulu", "CMB": "na Sri Lankę",
    "MLE": "na Malediwy", "ZNZ": "na Zanzibar", "DXB": "do Dubaju", "NYC": "do Nowego Jorku",
    "MIA": "do Miami", "CUN": "do Cancún", "LON": "do Londynu", "PAR": "do Paryża",
    "ROM": "do Rzymu", "MIL": "do Mediolanu", "BCN": "do Barcelony", "MAD": "do Madrytu",
    "LIS": "do Lizbony", "ATH": "do Aten", "IST": "do Stambułu", "TCI": "na Teneryfę",
    "RAK": "do Marrakeszu", "NAP": "do Neapolu", "VCE": "do Wenecji", "CPH": "do Kopenhagi",
    "OSL": "do Oslo", "STO": "do Sztokholmu", "AMS": "do Amsterdamu", "BRU": "do Brukseli",
    "DUB": "do Dublina", "EDI": "do Edynburga", "MLA": "na Maltę", "LCA": "na Cypr (Larnaka)",
    "PFO": "na Cypr (Pafos)", "HER": "na Kretę (Heraklion)", "CHQ": "na Kretę (Chania)",
    "RHO": "na Rodos", "CFU": "na Korfu", "AGP": "do Malagi", "ALC": "do Alicante",
    "PMI": "na Majorkę", "VLC": "do Walencji", "SVQ": "do Sewilli", "OPO": "do Porto",
    "FAO": "do Faro", "FNC": "na Maderę", "LPA": "na Gran Canarię", "ACE": "na Lanzarote",
    "FUE": "na Fuerteventurę", "NCE": "do Nicei", "CTA": "na Sycylię (Katania)",
    "PMO": "do Palermo", "BRI": "do Bari", "SPU": "do Splitu", "DBV": "do Dubrownika",
    "TIA": "do Tirany", "SOF": "do Sofii", "BOJ": "do Burgas", "TBS": "do Tbilisi",
    "KUT": "do Kutaisi", "EVN": "do Erywania", "HRG": "do Hurghady", "SSH": "do Szarm el-Szejk",
    "CAI": "do Kairu", "AGA": "do Agadiru", "AMM": "do Ammanu", "TLV": "do Tel Awiwu",
    "KBV": "do Krabi", "SIN": "do Singapuru", "KUL": "do Kuala Lumpur", "HKG": "do Hongkongu",
    "CHI": "do Chicago", "LAX": "do Los Angeles", "YTO": "do Toronto", "PUJ": "na Dominikanę",
    "HAV": "na Kubę", "REK": "na Islandię", "BER": "do Berlina", "VIE": "do Wiednia",
    "BUD": "do Budapesztu", "PRG": "do Pragi", "WAW": "do Warszawy", "KRK": "do Krakowa",
    "MXP": "do Mediolanu", "BGY": "do Bergamo",
}
MONTHS_GEN = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca",
              "sierpnia", "września", "października", "listopada", "grudnia"]
MONTHS_NOM = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec",
              "sierpień", "wrzesień", "październik", "listopad", "grudzień"]


def slug(text):
    """Adres strony tylko z małych liter a-z, cyfr i myślników."""
    t = str(text).replace("ł", "l").replace("Ł", "L").replace("ß", "ss").replace("đ", "d").replace("Đ", "D").replace("ı", "i")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii").lower()
    out = "".join(c if c.isalnum() else "-" for c in t)
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-") or "x"


def esc(s):
    return html.escape(str(s), quote=True)


# ---------------------------------------------------------------- szablon

# Ikona strony (samolot) - favicon.svg dla przeglądarek, PNG dla iPhone/Androida
FAVICON_SVG = r"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4f46e5"/><stop offset="1" stop-color="#db2777"/></linearGradient></defs><rect width="64" height="64" rx="14" fill="url(#g)"/><g transform="translate(32 32) rotate(45) scale(2.1) translate(-11.5 -12)"><path fill="#fff" d="M21 16v-2l-8-5V3.5c0-.83-.67-1.5-1.5-1.5S10 2.67 10 3.5V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5l8 2.5z"/></g></svg>"""
TOUCH_ICON_B64 = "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"

CSS = """
:root{--ink:#0f172a;--muted:#64748b;--bg:#f8fafc;--card:#fff;--line:#e2e8f0;
--brand:#4f46e5;--brand2:#06b6d4;--hot:#ef4444;--ok:#16a34a}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
color:var(--ink);background:var(--bg);line-height:1.5}
a{color:var(--brand);text-decoration:none}a:hover{text-decoration:underline}
.wrap{max-width:1080px;margin:0 auto;padding:0 20px}
header.top{background:#fff;border-bottom:1px solid var(--line)}
header.top .wrap{display:flex;align-items:center;justify-content:space-between;height:64px}
.logo{font-weight:800;font-size:22px;color:var(--ink);white-space:nowrap}td b{white-space:nowrap}.nav{white-space:nowrap}.logo span{color:var(--brand)}
.nav a{margin-left:18px;color:var(--ink);font-weight:500}
.hero{background:linear-gradient(135deg,var(--brand),var(--brand2));color:#fff;padding:48px 0}
.hero h1{margin:0 0 8px;font-size:clamp(28px,4vw,42px);line-height:1.15}
.hero p{margin:0 0 20px;opacity:.92;font-size:18px}
.btn{display:inline-block;background:#fff;color:var(--brand);font-weight:700;padding:12px 20px;
border-radius:999px}.btn:hover{text-decoration:none;opacity:.92}
.btn.dark{background:var(--brand);color:#fff}
section{padding:32px 0}h2{font-size:24px;margin:0 0 16px}
.grid{display:grid;gap:16px;grid-template-columns:repeat(auto-fill,minmax(240px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px;
display:flex;flex-direction:column;gap:6px}
.card .route{font-weight:700;font-size:17px}.card .price{font-size:28px;font-weight:800}
.card .meta{color:var(--muted);font-size:14px}
.badge{display:inline-block;background:#fee2e2;color:var(--hot);font-weight:700;font-size:13px;
padding:2px 10px;border-radius:999px;align-self:flex-start}
.card .go{margin-top:auto;padding-top:8px;font-weight:700}
.card .kiwi{font-weight:600;color:#0a8f6a}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--line);border-radius:12px;overflow:hidden}
th,td{padding:12px 14px;text-align:left;border-bottom:1px solid var(--line)}th{background:#f1f5f9;font-size:14px}
tr:last-child td{border-bottom:0}.best{background:#f0fdf4}
.extras{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0}
.extras a{background:#eef2ff;padding:8px 14px;border-radius:999px;font-weight:600}
.pills a{display:inline-block;margin:0 8px 8px 0;background:#fff;border:1px solid var(--line);
padding:6px 12px;border-radius:999px;color:var(--ink)}
.tg{background:#e0f2fe;border-radius:16px;padding:20px;display:flex;gap:16px;align-items:center;
justify-content:space-between;flex-wrap:wrap}
.note{color:var(--muted);font-size:14px}
footer{border-top:1px solid var(--line);padding:28px 0;color:var(--muted);font-size:14px;background:#fff}
.crumbs{font-size:14px;color:var(--muted);margin:16px 0 0}
.tiles{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(200px,1fr))}
.tile{display:flex;gap:12px;align-items:center;background:#fff;border:1px solid var(--line);
border-radius:14px;padding:14px 16px;color:var(--ink)}.tile:hover{border-color:var(--brand);text-decoration:none}
.tile .ti{font-size:26px}section.alt{background:#eef2ff}
.hs{display:flex;gap:8px;max-width:620px;flex-wrap:wrap}
.hs input{flex:1;min-width:200px;padding:14px 16px;border-radius:999px;border:0;font-size:16px}
.hs button{padding:12px 20px;border-radius:999px;border:0;background:#0f172a;color:#fff;font-weight:700;font-size:16px;cursor:pointer}
.filters{display:grid;gap:10px;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));background:#fff;
border:1px solid var(--line);border-radius:16px;padding:16px;margin:-40px 0 20px;position:relative}
.filters label{font-size:13px;color:var(--muted);display:flex;flex-direction:column;gap:4px}
.filters input,.filters select{padding:10px;border:1px solid var(--line);border-radius:10px;font-size:15px;background:#fff}
.quizcta{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;margin:16px 0;
padding:18px 22px;border-radius:16px;background:linear-gradient(120deg,#7c3aed,#db2777);color:#fff!important;text-decoration:none}
.quizcta b{font-size:22px;display:block}.quizcta span{opacity:.92}.quizcta em{font-style:normal;background:#fff;color:#7c3aed;
padding:10px 16px;border-radius:999px;font-weight:700;white-space:nowrap}
.filters .wide{grid-column:1/-1}
.card{position:relative}.card .route a{color:inherit;text-decoration:none}
.card .route a::after{content:"";position:absolute;inset:0;border-radius:16px}
.card a:not(.rl),.card button{position:relative;z-index:1;align-self:flex-start}
.card:has(.rl):hover{border-color:#a5b4fc;box-shadow:0 6px 20px #4f46e522}
.flag{width:22px;height:16px;border-radius:3px;vertical-align:-2px;margin-left:6px;box-shadow:0 0 0 1px #0001}
.deal{display:inline-block;background:#dcfce7;color:#15803d;font-weight:700;font-size:13px;padding:3px 9px;border-radius:999px;margin-bottom:4px}
.share{background:none;border:0;padding:0;margin-top:2px;color:var(--muted);font:inherit;font-size:14px;cursor:pointer;text-align:left}
.share:hover{color:var(--ink)}
.chart{display:flex;align-items:flex-end;gap:8px;height:170px;margin:10px 0 4px;padding:10px;background:#fff;border:1px solid var(--line);border-radius:16px}
.chart div{flex:1;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;height:100%;font-size:12px;color:var(--muted)}
.chart i{display:block;width:100%;max-width:46px;background:#c7d2fe;border-radius:8px 8px 3px 3px;margin:4px 0}
.chart .min i{background:linear-gradient(#7c3aed,#db2777)}.chart .min b{color:#7c3aed}
.chart b{font-size:12px;color:var(--ink);white-space:nowrap}
.pills a.on{background:#4f46e5;color:#fff;border-color:#4f46e5}.chk{flex-direction:row!important;align-items:center;gap:8px!important}
#count{color:var(--muted);margin:0 0 12px}#more{margin:16px auto;display:block}
.quiz{background:#fff;border:1px solid var(--line);border-radius:18px;padding:22px;margin:-40px 0 20px;position:relative}
.qbar{height:6px;background:#e2e8f0;border-radius:9px;overflow:hidden;margin-bottom:12px}.qbar span{display:block;height:100%;background:var(--brand);transition:width .3s}
.qopts{display:grid;gap:10px;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));margin:14px 0}
.qopts button{padding:14px;border:1px solid var(--line);border-radius:12px;background:#f8fafc;font-size:15px;text-align:left;cursor:pointer}
.qopts button:hover{border-color:var(--brand);background:#eef2ff}.qback{background:none;border:0;color:var(--brand);cursor:pointer;font-size:15px}
.card.big{border:2px solid var(--brand)}#qres{padding-top:28px}
.tbl{overflow-x:auto;-webkit-overflow-scrolling:touch}
@media(max-width:600px){.nav a{margin-left:10px;font-size:13px}.logo{font-size:18px}.logo i{display:none}
th,td{padding:10px 8px;font-size:14px}.hide-m{display:none}.hero{padding:32px 0}}
"""


SEARCH_HERO = r"""<div class="hero"><div class="wrap"><h1>🔍 Wyszukiwarka tanich lotów</h1>
<p>Połącz filtry: skąd, dokąd, kiedy i na jak długo</p></div></div>
"""

SEARCH_BODY = r"""<section style="padding-top:0"><div class="wrap">
<div class="filters"><input type="hidden" id="k">
<label class="wide">Dokąd? (miasto albo kraj)<input id="q" list="dl" placeholder="np. Budapeszt, Grecja, Bali" autocomplete="off"><datalist id="dl"></datalist></label>
<label>Skąd<select id="o"><option value="">Wszystkie lotniska</option></select></label>
<label>Miesiąc<select id="m"><option value="">Dowolny</option></select></label>
<label>Ile dni<select id="n"><option value="">Dowolnie</option><option value="weekend">Weekend (2–4 dni)</option>
<option value="tydzien">Tydzień (5–9 dni)</option><option value="dluzej">Dłużej (10+ dni)</option></select></label>
<label>Region<select id="r"><option value="">Cały świat</option><option>Europa</option><option>Azja</option>
<option>Ameryka</option><option>Afryka</option><option value="BliskiWschód">Bliski Wschód</option><option>Oceania</option></select></label>
<label>Przesiadki<select id="z"><option value="">Dowolnie</option><option value="0">Bez przesiadek</option>
<option value="1">Maks. 1 przesiadka</option><option value="2">Maks. 2 przesiadki</option></select></label>
<label>Cena do (zł)<input id="x" type="number" min="0" step="50" placeholder="bez limitu"></label>
<label>Sortuj<select id="s"><option value="deal">🔥 Okazje</option><option value="price">Od najtańszych</option><option value="date">Od najbliższych</option></select></label>
<input id="a" type="checkbox" hidden>
</div>
<a class="quizcta" href="__ROOT__pomysl/"><div><b>🤔 Nie wiesz, dokąd lecieć?</b><span>Odpowiedz na 5 krótkich pytań – dobierzemy kierunek, pogodę i najtańszy lot.</span></div><em>Znajdź pomysł →</em></a>
__QUICK__<p id="count">Wczytuję loty…</p>
<div class="grid" id="res"></div>
<button class="btn dark" id="more" hidden>Pokaż więcej</button>
<p class="note">Ceny w obie strony z wyszukiwań z ostatnich 48 h – mogą się zmienić, sprawdź przed zakupem. Linki partnerskie.</p>
</div></section>
<section><div class="wrap"><div class="tg"><div><b>🔔 Alerty o spadkach cen</b><br>
<span class="note">Gdy cena spadnie, napiszemy na Telegramie.</span></div>
<a class="btn dark" href="https://t.me/{TG}" rel="nofollow">Dołącz do kanału</a></div></div></section>
<script>
(function(){
const $=id=>document.getElementById(id);
const norm=s=>(s||"").toString().replace(/ł/g,"l").replace(/Ł/g,"L").normalize("NFD").replace(/[̀-ͯ]/g,"").toLowerCase().trim();
const MON=["styczeń","luty","marzec","kwiecień","maj","czerwiec","lipiec","sierpień","wrzesień","październik","listopad","grudzień"];
const DAYS=["nd","pon","wt","śr","czw","pt","sob"];
let D,shown=__SHOWN__,regionNames;const START=__SHOWN__;
try{regionNames=new Intl.DisplayNames(["pl"],{type:"region"});}catch(e){regionNames=null;}
const fmt=n=>n.toString().replace(/\B(?=(\d{3})+(?!\d))/g," ")+" zł";
const dt=s=>new Date(s+"T12:00:00");
const days=(a,b)=>Math.round((dt(b)-dt(a))/864e5);
function isWeekend(a,b){const w1=dt(a).getDay(),w2=dt(b).getDay(),n=days(a,b);return [4,5,6].includes(w1)&&[0,1].includes(w2)&&n>=1&&n<=4;}
function lenOk(v,a,b){const n=days(a,b);if(!v)return true;if(v==="weekend")return isWeekend(a,b);if(v==="tydzien")return n>=5&&n<=9;return n>=10&&n<=30;}
function link(path){const u="https://www.aviasales.com"+path;
 if(D.tpl)return D.tpl.replace("{u}",encodeURIComponent(u));return u+(u.includes("?")?"&":"?")+"marker="+D.mk;}
function flag(cc){return cc&&cc.length===2?'<img class="flag" src="https://flagcdn.com/w40/'+cc.toLowerCase()+'.png" alt="" width="22" height="16" loading="lazy">':'';}
function esc(x){return String(x).replace(/&/g,"&amp;").replace(/"/g,"&quot;").replace(/</g,"&lt;");}
function kiwi(o,d,a,b){if(!D.kt)return "";const kd=x=>x.slice(8,10)+"-"+x.slice(5,7)+"-"+x.slice(0,4);const u="https://www.kiwi.com/deep?from="+o+"&to="+d+"&departure="+kd(a)+"&return="+kd(b);
 return '<a class="kiwi" href="'+D.kt.replace("{u}",encodeURIComponent(u))+'" rel="nofollow sponsored" target="_blank">🥝 Porównaj ceny na Kiwi →</a>';}
function countryName(cc){try{return regionNames&&cc?regionNames.of(cc):"";}catch(e){return "";}}
function init(){
 const o=$("o");Object.entries(D.o).forEach(([k,v])=>o.add(new Option(v[0],k)));
 const k=$("k");
  const ms=$("m");D.m.forEach(m=>{const [y,mm]=m.split("-");ms.add(new Option(MON[+mm-1][0].toUpperCase()+MON[+mm-1].slice(1)+" "+y,m));});
 D.idx={};const names=new Set();
 Object.entries(D.d).forEach(([c,v])=>{const cn=countryName(v[2]);D.idx[c]=norm([v[0],v[1],c,cn].join(" | "));names.add(v[0]);if(cn)names.add(cn);});
 const dl=$("dl");[...names].sort((a,b)=>a.localeCompare(b,"pl")).forEach(n=>{const op=document.createElement("option");op.value=n;dl.appendChild(op);});
 const P=new URLSearchParams(location.search);
 [["q","q"],["o","skad"],["k","kiedy"],["m","miesiac"],["n","dni"],["r","region"],["z","przesiadki"],["x","max"],["s","sort"]].forEach(([id,p])=>{if(P.get(p))$(id).value=P.get(p);});
 const kk=P.get("kiedy")||"";if(kk.startsWith("m:")){$("m").value=kk.slice(2);$("k").value="";}
 if(P.get("wszystkie")==="1")$("a").checked=true;
 const pills=[...document.querySelectorAll("a[data-ev]")];
 const mark=()=>pills.forEach(a=>a.classList.toggle("on",!!a.dataset.ev&&a.dataset.ev===$("k").value));
 pills.forEach(a=>a.addEventListener("click",e=>{e.preventDefault();const v=a.dataset.ev;
  const on=v&&$("k").value!==v;
  $("k").value=on?v:"";if(on)$("m").value="";
  mark();shown=START;run();}));
 ["m"].forEach(id=>$(id).addEventListener("change",()=>{if($("k").value){$("k").value="";mark();}}));
 mark();
 ["q","o","k","m","n","r","z","x","s","a"].forEach(id=>$(id).addEventListener(id==="q"||id==="x"?"input":"change",()=>{shown=START;run();}));
 $("more").onclick=()=>{shown+=START;run();};
 run();
}
function run(){
 const q=norm($("q").value),o=$("o").value,k=$("k").value,mo=$("m").value,n=$("n").value,r=$("r").value,z=$("z").value,x=+$("x").value||0,s=$("s").value,all=$("a").checked;
 const P=new URLSearchParams();if($("q").value)P.set("q",$("q").value);if(o)P.set("skad",o);if(k)P.set("kiedy",k);if(mo)P.set("miesiac",mo);if(n)P.set("dni",n);
 if(r)P.set("region",r);if(z)P.set("przesiadki",z);if(x)P.set("max",x);if(s!=="deal")P.set("sort",s);if(all)P.set("wszystkie","1");
 history.replaceState(null,"",location.pathname+(P.toString()?"?"+P:""));
 let ev=null;if(k.startsWith("ev:"))ev=D.ev.find(e=>e.k===k);
 const today=new Date().toISOString().slice(0,10);
 let res=D.t.filter(t=>{
  const [to,td,a,b,p,tr]=t;if(a<today)return false;
  if(z!==""&&tr>+z)return false;
  if(o&&to!==o)return false;if(x&&p>x)return false;
  const di=D.d[td];if(!di)return false;if(r&&di[3]!==r)return false;
  if(q&&!D.idx[td].includes(q))return false;
  if(ev&&!(a>=ev.dep[0]&&a<=ev.dep[1]&&b>=ev.ret[0]&&b<=ev.ret[1]))return false;
  if(mo&&a.slice(0,7)!==mo)return false;
  return lenOk(n,a,b);
 });
 res.sort((u,v)=>s==="date"?(u[2]<v[2]?-1:u[2]>v[2]?1:u[4]-v[4]):s==="deal"?((v[7]>=10?v[7]:0)-(u[7]>=10?u[7]:0)||u[4]-v[4]):u[4]-v[4]);
 if(!all){const seen=new Set();res=res.filter(t=>{const key=t[0]+t[1];if(seen.has(key))return false;seen.add(key);return true;});}
 $("count").textContent=res.length?("Znaleziono: "+res.length+(all?" terminów":" połączeń (najtańszy termin dla każdego)")):"Brak lotów dla tych filtrów – spróbuj poluzować filtry.";
 $("res").innerHTML=res.slice(0,shown).map(t=>{
  const [to,td,a,b,p,tr,path,dc]=t,di=D.d[td],nd=days(a,b),pg=D.p[to+"-"+td];
  const dt2=a.slice(8,10)+'.'+a.slice(5,7)+'–'+b.slice(8,10)+'.'+b.slice(5,7);
  return '<div class="card">'+(dc>=10?'<span class="deal">🔥 '+dc+'% taniej niż typowo w roku</span>':'')
  +'<div class="route">'+(pg?'<a class="rl" href="__ROOT__'+pg+'">':'')+D.o[to][0]+' → '+di[0]+(pg?'</a>':'')+flag(di[2])+'</div><div class="price">'+fmt(p)+'</div>'
  +'<div class="meta">📅 '+DAYS[dt(a).getDay()]+' '+a.slice(8,10)+'.'+a.slice(5,7)+' – '+DAYS[dt(b).getDay()]+' '+b.slice(8,10)+'.'+b.slice(5,7)+'.'+b.slice(0,4)+' · '+nd+' dni</div>'
  +'<div class="meta">'+(tr===0?'🛫 bez przesiadek':'🔁 przesiadki: '+tr)+'</div>'
  +'<a class="go" href="'+link(path)+'" rel="nofollow sponsored" target="_blank">Sprawdź lot →</a>'+kiwi(to,td,a,b)
  +(pg?'<a href="__ROOT__'+pg+'">📊 Ceny i terminy →</a>':'')
  +'<button class="share" data-t="'+esc('✈️ '+D.o[to][0]+' → '+di[0]+' za '+fmt(p)+' ('+dt2+')')+'" data-u="__ROOT__'+(pg||'')+'">📤 Wyślij znajomemu</button></div>';}).join("");
 $("more").hidden=res.length<=shown;
}
fetch("__ROOT__data/search.json").then(r=>r.json()).then(d=>{D=d;init();}).catch(()=>{$("count").textContent="Nie udało się wczytać danych.";});
})();
</script>"""


QUIZ_BODY = r"""<div class="hero"><div class="wrap"><h1>🤔 Nie wiesz, dokąd lecieć?</h1>
<p>Odpowiedz na 5 krótkich pytań – dobierzemy kierunek, pogodę i najtańszy lot.</p></div></div>
<section style="padding-top:0"><div class="wrap"><div class="quiz" id="quiz">
<div class="qbar"><span id="qbar"></span></div>
<p class="note" id="qstep"></p><h2 id="qtitle">Wczytuję…</h2>
<div class="qopts" id="qopts"></div>
<button class="qback" id="qback" hidden>← Wstecz</button>
</div>
<div id="qres"></div></div></section>
<script>
(function(){
const INFO=__INFO__;
const $=id=>document.getElementById(id);
const MON=["styczeń","luty","marzec","kwiecień","maj","czerwiec","lipiec","sierpień","wrzesień","październik","listopad","grudzień"];
const MON_LOC=["styczniu","lutym","marcu","kwietniu","maju","czerwcu","lipcu","sierpniu","wrześniu","październiku","listopadzie","grudniu"];
const DAYS=["nd","pon","wt","śr","czw","pt","sob"];
const TYPES={p:"☀️ Plaża i słońce",m:"🏛 Zwiedzanie miast",e:"🌴 Egzotyka i przygoda",n:"🏔 Natura i góry",i:"🎉 Imprezy i życie nocne"};
let D,step=0,ans={},regionNames;
try{regionNames=new Intl.DisplayNames(["pl"],{type:"region"});}catch(e){}
const fmt=n=>n.toString().replace(/\B(?=(\d{3})+(?!\d))/g," ")+" zł";
const dt=s=>new Date(s+"T12:00:00");
const days=(a,b)=>Math.round((dt(b)-dt(a))/864e5);
const isWeekend=(a,b)=>{const w1=dt(a).getDay(),w2=dt(b).getDay(),n=days(a,b);return [4,5,6].includes(w1)&&[0,1].includes(w2)&&n>=1&&n<=4;};
const lenOk=(v,a,b)=>{const n=days(a,b);if(!v)return true;if(v==="weekend")return isWeekend(a,b);if(v==="tydzien")return n>=5&&n<=9;return n>=10&&n<=30;};
const link=path=>{const u="https://www.aviasales.com"+path;return D.tpl?D.tpl.replace("{u}",encodeURIComponent(u)):u+(u.includes("?")?"&":"?")+"marker="+D.mk;};
const kiwi=(o,d,a,b)=>{if(!D.kt)return "";const kd=x=>x.slice(8,10)+"-"+x.slice(5,7)+"-"+x.slice(0,4);const u="https://www.kiwi.com/deep?from="+o+"&to="+d+"&departure="+kd(a)+"&return="+kd(b);
 return '<a class="kiwi" href="'+D.kt.replace("{u}",encodeURIComponent(u))+'" rel="nofollow sponsored" target="_blank">🥝 Porównaj ceny na Kiwi →</a>';};
const country=cc=>{try{return regionNames&&cc?regionNames.of(cc):"";}catch(e){return "";}};
function questions(){
 const o=[["","🌍 Obojętnie"]].concat(Object.entries(D.o).map(([k,v])=>[k,"✈️ "+v[0]]));
 const k=[["soon","⚡ Jak najszybciej (6 tygodni)"]].concat(D.ev.map(e=>[e.k,e.e+" "+e.n]),
   D.m.map(m=>{const [y,mm]=m.split("-");return ["m:"+m,"🗓 "+MON[+mm-1][0].toUpperCase()+MON[+mm-1].slice(1)+" "+y];}),[["","🤷 Obojętnie"]]);
 return [
  {key:"o",t:"Skąd lecisz?",opts:o},
  {key:"k",t:"Kiedy chcesz lecieć?",opts:k},
  {key:"n",t:"Na jak długo?",opts:[["weekend","🎒 Weekend (2–4 dni)"],["tydzien","🏖️ Tydzień (5–9 dni)"],["dluzej","🌴 Dłużej (10+ dni)"],["","🤷 Obojętnie"]]},
  {key:"b",t:"Jaki budżet na lot w obie strony?",opts:[["500","💸 do 500 zł"],["1000","💰 do 1 000 zł"],["2000","💳 do 2 000 zł"],["3500","✨ do 3 500 zł"],["0","🤑 Nieważne"]]},
  {key:"t",t:"Czego szukasz?",opts:Object.entries(TYPES)}
 ];
}
function show(){
 const Q=questions();
 if(step>=Q.length){results();return;}
 const q=Q[step];
 $("qbar").style.width=(step/Q.length*100)+"%";
 $("qstep").textContent="Pytanie "+(step+1)+" z "+Q.length;
 $("qtitle").textContent=q.t;
 $("qopts").innerHTML=q.opts.map(([v,l])=>'<button data-v="'+v+'">'+l+'</button>').join("");
 [...$("qopts").children].forEach(b=>b.onclick=()=>{ans[q.key]=b.dataset.v;step++;show();});
 $("qback").hidden=step===0;$("qres").innerHTML="";$("quiz").hidden=false;
}
function pick(relax){
 const today=new Date().toISOString().slice(0,10);
 const soon=new Date(Date.now()+42*864e5).toISOString().slice(0,10);
 const ev=D.ev.find(e=>e.k===ans.k);
 const budget=+ans.b||0;
 const out=[];
 for(const t of D.t){
  const [o,d,a,b,p,tr,path]=t;const inf=INFO[d];if(!inf||a<today)continue;
  if(!inf.t.includes(ans.t))continue;
  if(ans.o&&o!==ans.o)continue;
  if(relax<3&&budget&&p>budget)continue;
  if(relax<2){
   if(ans.k==="soon"&&a>soon)continue;
   if(ev&&!(a>=ev.dep[0]&&a<=ev.dep[1]&&b>=ev.ret[0]&&b<=ev.ret[1]))continue;
   if(ans.k&&ans.k.startsWith("m:")&&a.slice(0,7)!==ans.k.slice(2))continue;
  }
  if(relax<1&&!lenOk(ans.n,a,b))continue;
  const temp=inf.temp[+a.slice(5,7)-1];
  if(ans.t==="p"&&temp<(relax<1?21:19))continue;
  if(ans.t!=="p"&&temp<-2)continue;
  out.push({o,d,a,b,p,tr,path,temp});
 }
 out.sort((x,y)=>x.p-y.p);
 const seen=new Set(),res=[];
 for(const x of out){if(seen.has(x.d))continue;seen.add(x.d);res.push(x);if(res.length>=3)break;}
 return res;
}
function results(){
 let res=[],relax=0;
 for(;relax<4;relax++){res=pick(relax);if(res.length)break;}
 $("quiz").hidden=true;
 const why=x=>{const r=[];r.push(TYPES[ans.t].slice(2));if(ans.t==="p"||x.temp>=20)r.push("ok. "+x.temp+"°C");
   if(+ans.b&&x.p<=+ans.b)r.push("w budżecie");return r.join(" · ");};
 const card=(x,big)=>{const inf=INFO[x.d],di=D.d[x.d]||[x.d],m=+x.a.slice(5,7)-1,pg=D.p[x.o+"-"+x.d];
  return '<div class="card'+(big?' big':'')+'"><div class="route">'+(pg?'<a class="rl" href="../'+pg+'">':'')+D.o[x.o][0]+' → '+di[0]+(pg?'</a>':'')
  +(country(di[2])&&country(di[2])!==di[0]?' <span class="note">('+country(di[2])+')</span>':'')+'</div>'
  +'<div class="price">'+fmt(x.p)+'</div>'
  +'<p style="margin:4px 0">'+inf.opis+'</p>'
  +'<div class="meta">🌡 ok. '+x.temp+'°C w dzień w '+MON_LOC[m]+'</div>'
  +'<div class="meta">📅 '+DAYS[dt(x.a).getDay()]+' '+x.a.slice(8,10)+'.'+x.a.slice(5,7)+' – '+DAYS[dt(x.b).getDay()]+' '+x.b.slice(8,10)+'.'+x.b.slice(5,7)+' · '+days(x.a,x.b)+' dni · '+(x.tr===0?'bez przesiadek':'przesiadki: '+x.tr)+'</div>'
  +'<div class="meta">✅ '+why(x)+'</div>'
  +'<a class="go" href="'+link(x.path)+'" rel="nofollow sponsored" target="_blank">Sprawdź lot →</a>'+kiwi(x.o,x.d,x.a,x.b)
  +(pg?'<a href="../'+pg+'">📊 Ceny i terminy →</a>':'')+'</div>';};
 const note=relax>0?'<p class="note">Nie było idealnego dopasowania, więc trochę poluzowaliśmy '+["","długość wyjazdu","termin","budżet"][Math.min(relax,3)]+'.</p>':'';
 $("qres").innerHTML=res.length?('<h2>✨ Nasze propozycje dla Ciebie</h2>'+note
   +'<div class="grid">'+res.slice(0,3).map(x=>card(x,true)).join("")+'</div>'
   +'<p style="margin-top:20px"><button class="btn dark" id="again">🔄 Zacznij od nowa</button> '
   +'<a class="btn" style="border:1px solid var(--line)" href="../szukaj/'+(ans.o?'?skad='+ans.o:'')+'">🔍 Wyszukiwarka z filtrami</a></p>')
   :('<h2>Nic nie znaleźliśmy 😕</h2><p>Spróbuj innego terminu albo budżetu.</p><button class="btn dark" id="again">🔄 Zacznij od nowa</button>');
 $("again").onclick=()=>{step=0;ans={};show();};
 window.scrollTo({top:0,behavior:"smooth"});
}
$("qback").onclick=()=>{if(step>0){step--;show();}};
fetch("../data/search.json").then(r=>r.json()).then(d=>{D=d;show();}).catch(()=>{$("qtitle").textContent="Nie udało się wczytać danych.";});
})();
</script>"""


import hashlib
CSS_VER = hashlib.md5(CSS.encode()).hexdigest()[:8]


def page(cfg, path, title, description, body, depth):
    root = "../" * depth
    tg = cfg["telegram"]
    canonical = cfg["site_url"].rstrip("/") + "/" + path.replace("index.html", "")
    return f"""<!DOCTYPE html>
<html lang="pl"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
<meta name="google-site-verification" content="{GOOGLE_VERIFICATION}">
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(description)}">
<meta property="og:type" content="website"><meta property="og:url" content="{esc(canonical)}">
<link rel="icon" href="{root}favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{root}apple-touch-icon.png">
<meta name="theme-color" content="#4f46e5">
<link rel="stylesheet" href="{root}assets/style.css?v={CSS_VER}">
</head><body>
<header class="top"><div class="wrap">
<a class="logo" href="{root}">Ale<span>Odlot</span><i style="font-style:normal"> ✈️</i></a>
<nav class="nav"><a href="{root}szukaj/">🔍 Szukaj</a><a href="{root}pomysl/">💡 Pomysł</a>
<a href="https://t.me/{esc(tg)}" rel="nofollow">Telegram</a></nav>
</div></header>
{body}
<footer><div class="wrap">
<p><b>{SITE_NAME}</b> – codziennie sprawdzamy ceny lotów z Polski, Pragi i Berlina.
Ceny pochodzą z wyszukiwań z ostatnich 48 h i mogą się zmienić – zawsze sprawdź przed zakupem.</p>
<p>Linki na stronie są linkami partnerskimi: jeśli kupisz przez nie bilet, możemy dostać prowizję.
Ty nie płacisz nic więcej.</p>
<p>Aktualizacja: {datetime.now().strftime("%d.%m.%Y %H:%M")}</p>
</div></footer>
<script>document.addEventListener("click",e=>{{const b=e.target.closest(".share");if(!b)return;e.preventDefault();
const u=new URL(b.dataset.u||location.href,location.href).href,t=b.dataset.t;
if(navigator.share){{navigator.share({{title:"AleOdlot",text:t,url:u}}).catch(()=>{{}});}}
else{{window.open("https://wa.me/?text="+encodeURIComponent(t+" "+u),"_blank");}}}});</script>
</body></html>"""


def pln(v):
    return f"{int(round(v)):,}".replace(",", " ") + " zł"


def nice(iso):
    try:
        return date.fromisoformat(iso[:10]).strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return ""


def nice_short(iso):
    try:
        return date.fromisoformat(iso[:10]).strftime("%d.%m")
    except (TypeError, ValueError):
        return ""


def dates_txt(t):
    if t.get("return_at"):
        return f"{nice_short(t['departure_at'])} – {nice(t['return_at'])}"
    return f"{nice(t.get('departure_at'))} (w jedną stronę)"


def airhelp_box(cfg):
    links = dict(cfg.get("static_links", []))
    if "airhelp" not in links:
        return ""
    return f"""<section><div class="wrap"><div class="tg" style="background:#fef3c7">
<div><b>✈️ Lot opóźniony lub odwołany?</b><br>
<span class="note">Przy opóźnieniu ponad 3 h możesz mieć prawo do odszkodowania do 600 € (przepisy UE). Sprawdź za darmo.</span></div>
<a class="btn dark" href="{esc(links['airhelp'])}" rel="nofollow sponsored">Sprawdź odszkodowanie</a>
</div></div></section>"""


def tg_box(cfg):
    return f"""<section><div class="wrap"><div class="tg">
<div><b>🔔 Chcesz dostawać okazje od razu?</b><br>
<span class="note">Alerty o spadkach cen, zestawienia na majówkę, ferie i weekendy – za darmo na Telegramie.</span></div>
<a class="btn dark" href="https://t.me/{esc(cfg['telegram'])}" rel="nofollow">Dołącz do kanału</a>
</div></div></section>"""


# ---------------------------------------------------------------- dane

def collect(history, origins):
    """routes[(o,d)] = lista biletów (po miesiącach) posortowana po dacie."""
    latest = history.get("latest", {})
    routes = {}
    today = date.today().isoformat()
    for key, t in latest.items():
        try:
            o, d, y, m = key.split("-")
        except ValueError:
            continue
        if o not in origins or (t.get("departure_at") or "")[:10] < today:
            continue
        routes.setdefault((o, d), []).append(dict(t, month=f"{y}-{m}"))
    for v in routes.values():
        v.sort(key=lambda x: x["month"])
    return routes


def typical_prices(history, min_months=6):
    """Typowa cena trasy = 30. percentyl najtańszych cen z kolejnych miesięcy (rok do przodu)."""
    by_route = {}
    for key, t in history.get("latest", {}).items():
        try:
            o, d, _y, _m = key.split("-")
        except ValueError:
            continue
        if t.get("price"):
            by_route.setdefault((o, d), []).append(float(t["price"]))
    def p30(vals):
        v = sorted(vals)
        k = (len(v) - 1) * 0.3
        lo, hi = int(k), min(int(k) + 1, len(v) - 1)
        return v[lo] + (v[hi] - v[lo]) * (k - lo)
    return {k: p30(v) for k, v in by_route.items() if len(v) >= min_months}


def usual_price(history, o, d):
    return typical_prices(history).get((o, d))


# ---------------------------------------------------------------- strony

def quick_pills(lists):
    """Wydarzenia jako przyciski pod filtrami (klik = filtr, drugi klik = wyłącz)."""
    quick = "".join(f'<a href="?kiedy={esc(k)}#szukaj" data-ev="{esc(k)}">{esc(l["emoji"])} {esc(l["name"])}</a>'
                    for k, l in sorted(lists.items(), key=lambda x: x[1]["sort"]) if l["kind"] == "event")
    if not quick:
        return ""
    return (f'<div class="pills"><b style="margin-right:6px">🎉 Wydarzenia:</b>{quick}'
            f'<a href="#szukaj" data-ev="">✖ Wyczyść</a></div>')


def flag(cfg, d):
    cc = (cfg["geo_country"](d) or "").lower()
    return (f'<img class="flag" src="https://flagcdn.com/w40/{cc}.png" alt="" width="22" height="16" loading="lazy">'
            if len(cc) == 2 else "")


def share_btn(text, url):
    return f'<button class="share" data-t="{esc(text)}" data-u="{esc(url)}">📤 Wyślij znajomemu</button>'


def route_card(cfg, o, d, t, link, href=None, drop=None):
    city = cfg["city"]
    if drop is None:
        drop = cfg.get("disc", lambda *a: 0)(o, d, t)
    badge = f'<span class="deal">🔥 {drop:.0%} taniej niż typowo w roku</span>' if drop and drop >= 0.1 else ""
    more = f'<a href="{href}">📊 Ceny i terminy →</a>' if href else ""
    share = share_btn(f"✈️ {city(o)} → {city(d)} za {pln(t['price'])} ({dates_txt(t)})", href or "")
    return f"""<div class="card">{badge}
<div class="route">{f'<a class="rl" href="{href}">' if href else ""}{esc(city(o))} → {esc(city(d))}{"</a>" if href else ""}{flag(cfg, d)}</div>
<div class="price">{pln(t['price'])}</div>
<div class="meta">📅 {esc(dates_txt(t))}</div>
<div class="meta">{'🛫 bez przesiadek' if t.get('transfers') == 0 else f"🔁 przesiadki: {t.get('transfers', '?')}"}</div>
<a class="go" href="{esc(link)}" rel="nofollow sponsored">Sprawdź lot →</a>{kiwi_btn(cfg, o, d, t)}{more}{share}
</div>"""


def kiwi_btn(cfg, o, d, t):
    k = cfg.get("kiwi_for") and cfg["kiwi_for"](o, d, t)
    return f'<a class="kiwi" href="{esc(k)}" rel="nofollow sponsored">🥝 Porównaj ceny na Kiwi →</a>' if k else ""


def extras_html(cfg, o, d, t):
    items = [f'<a href="{esc(link)}" rel="nofollow sponsored">{esc(label)}</a>'
             for label, link in cfg["pick_extras"](cfg["extra_urls"](d, t, o), cfg["links"])
             if not ("Kiwi" in label and cfg.get("kiwi_tpl"))]
    if not items:
        return ""
    return '<h2>Przyda się w podróży</h2><div class="extras">' + "".join(items) + "</div>"


def price_chart(tickets, best):
    """Słupki: najtańsza cena w kolejnych miesiącach (najtańszy miesiąc wyróżniony)."""
    ts = sorted(tickets, key=lambda x: x["month"])
    if len(ts) < 2:
        return ""
    top = max(x["price"] for x in ts)
    bars = "".join(
        f'<div class="{"min" if x is best else ""}"><b>{int(round(x["price"]))}</b>'
        f'<i style="height:{max(8, round(x["price"] / top * 100))}%"></i>'
        f'{MONTHS_NOM[int(x["month"][5:7]) - 1][:3]}</div>' for x in ts)
    return f'<h2>📊 Ceny w kolejnych miesiącach (zł)</h2><div class="chart">{bars}</div>'


def make_disc(history):
    """O ile taniej niż TYPOWA cena tej trasy w ciągu roku (0 = nie taniej / brak danych)."""
    typ = typical_prices(history)

    def disc(o, d, t):
        usual = typ.get((o, d))
        return max(0.0, 1 - t["price"] / usual) if usual else 0
    return disc


def build(history, cfg):
    cfg.setdefault("disc", make_disc(history))
    out = Path(cfg["out_dir"])
    if out.exists():
        shutil.rmtree(out)
    (out / "assets").mkdir(parents=True)
    (out / "assets" / "style.css").write_text(CSS, encoding="utf-8")
    (out / "favicon.svg").write_text(FAVICON_SVG, encoding="utf-8")
    import base64
    (out / "apple-touch-icon.png").write_bytes(base64.b64decode(TOUCH_ICON_B64))
    (out / ".nojekyll").write_text("", encoding="utf-8")

    origins = cfg["origins"]
    city, link_for = cfg["city"], cfg["link_for"]
    routes = collect(history, origins)
    lists = cfg.get("lists", {})
    urls = []

    def write(path, title, desc, body, depth):
        f = out / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(page(cfg, path, title, desc, body, depth), encoding="utf-8")
        urls.append(path.replace("index.html", ""))

    def frm_of(o):
        return FROM_PHRASE.get(o, "z " + city(o))

    used_slugs = {}

    def dest_slug(o, d):
        key = (o, d)
        if key not in used_slugs:
            base = slug(city(d))
            if base == "x" or any(v == base for (oo, _), v in used_slugs.items() if oo == o):
                base = f"{base}-{d.lower()}" if base != "x" else d.lower()
            used_slugs[key] = base
        return used_slugs[key]

    def route_path(o, d):
        return f"{slug(frm_of(o))}/{dest_slug(o, d)}/index.html"

    def route_title(o, d):
        to = TO_PHRASE.get(d)
        return f"{frm_of(o)} {to}" if to else f"{frm_of(o)} – {city(d)}"

    def list_path(key, lst):
        kind = lst["kind"]
        if kind == "event":
            return f"wydarzenia/{slug(lst['name'])}/index.html"
        if kind == "month":
            return f"miesiace/{slug(lst['name'])}/index.html"
        return f"jak-dlugo/{lst['slug']}/index.html"

    # --- strony tras
    cheapest_by_route = {}
    for (o, d), tickets in routes.items():
        best = min(tickets, key=lambda x: x["price"])
        cheapest_by_route[(o, d)] = best
        usual = usual_price(history, o, d)
        rt = route_title(o, d)
        pair = f"{city(o)} – {city(d)}"
        rows = []
        for t in tickets:
            cls = ' class="best"' if t is best else ""
            y, m = t["month"].split("-")
            rows.append(f"<tr{cls}><td>{MONTHS_NOM[int(m) - 1].capitalize()} {y}</td>"
                        f"<td><b>{pln(t['price'])}</b></td><td>{esc(dates_txt(t))}</td>"
                        f"<td class='hide-m'>{'bez przesiadek' if t.get('transfers') == 0 else t.get('transfers', '?')}</td>"
                        f'<td><a href="{esc(link_for(t))}" rel="nofollow sponsored">Sprawdź →</a>'
                        + (f'<br><a class="note" href="{esc(cfg["kiwi_for"](o, d, t))}" rel="nofollow sponsored">🥝 Kiwi</a>'
                           if cfg.get("kiwi_tpl") else "") + '</td></tr>')
        bm = int(best["month"][5:7]) - 1
        intro = (f"Najtańszy lot na trasie {esc(pair)} w najbliższych miesiącach kosztuje od "
                 f"<b>{pln(best['price'])}</b> (termin: {esc(dates_txt(best))}).")
        if usual:
            intro += f" Typowa cena na tej trasie w ciągu roku to ok. <b>{pln(usual)}</b>."
        faq = f"""<h2>Najczęstsze pytania</h2>
<p><b>Kiedy najtaniej lecieć na trasie {esc(pair)}?</b><br>Według naszych danych najniższe ceny są w miesiącu:
{MONTHS_NOM[bm]} {best['month'][:4]} – od {pln(best['price'])}.</p>
<p><b>Ile kosztuje lot {esc(pair)}?</b><br>W najbliższych miesiącach od {pln(best['price'])}
do {pln(max(x['price'] for x in tickets))} w obie strony, w zależności od terminu.</p>
<p><b>Jak nie przegapić promocji?</b><br>Dołącz do naszego kanału na Telegramie – wysyłamy alert,
gdy cena jest o {round(float(os.environ.get('DROP', '0.30')) * 100)}% lub więcej niższa niż typowo w ciągu roku.</p>"""
        body = f"""<div class="hero"><div class="wrap">
<h1>Tanie loty {esc(rt)}</h1><p>Od {pln(best['price'])} w obie strony · ceny sprawdzane 2× dziennie</p>
<a class="btn" href="{esc(link_for(best))}" rel="nofollow sponsored">Najtańszy termin →</a></div></div>
<section><div class="wrap">
<p class="crumbs"><a href="../../">Strona główna</a> › <a href="../">Loty {esc(frm_of(o))}</a></p>
<p>{intro}</p>
<h2>Ceny w kolejnych miesiącach</h2>
{price_chart(tickets, best)}
<div class="tbl"><table><tr><th>Miesiąc</th><th>Cena od</th><th>Termin</th><th class="hide-m">Przesiadki</th><th></th></tr>{''.join(rows)}</table></div>
<p class="note">Ceny z wyszukiwań z ostatnich 48 h. Mogą się zmienić – sprawdź przed zakupem.</p>
{extras_html(cfg, o, d, best)}
{faq}
</div></section>{airhelp_box(cfg)}{tg_box(cfg)}"""
        write(route_path(o, d), f"Tanie loty {rt} od {pln(best['price'])} | {SITE_NAME}",
              f"Tanie loty {rt} od {pln(best['price'])}. Sprawdź ceny w kolejnych miesiącach "
              f"i najtańsze terminy – aktualizowane 2× dziennie.", body, 2)

    region_order = ["Europa", "Azja", "Ameryka", "Afryka", "BliskiWschód", "Oceania", "Inne"]
    region_name = {"BliskiWschód": "Bliski Wschód", "Inne": "Pozostałe"}

    # --- strony lotnisk (kierunki pogrupowane po regionach)
    for o in origins:
        items = sorted([(d, t) for (oo, d), t in cheapest_by_route.items() if oo == o],
                       key=lambda x: x[1]["price"])
        if not items:
            continue
        frm = frm_of(o)
        groups = {}
        for d, t in items:
            groups.setdefault(cfg["region"](d) or "Inne", []).append((d, t))
        jump = " ".join(f'<a href="#{slug(r)}">{region_name.get(r, r)} ({len(groups[r])})</a>'
                        for r in region_order if r in groups)
        sections = ""
        for r in region_order:
            if r in groups:
                sections += (f'<h2 id="{slug(r)}">{region_name.get(r, r)}</h2><div class="grid">'
                             + "".join(route_card(cfg, o, d, t, link_for(t), href=f"{dest_slug(o, d)}/")
                                       for d, t in groups[r]) + "</div><br>")
        body = f"""<div class="hero"><div class="wrap"><h1>Tanie loty {esc(frm)}</h1>
<p>{len(items)} kierunków · najtańszy od {pln(items[0][1]['price'])}</p></div></div>
<section><div class="wrap"><p class="crumbs"><a href="../">Strona główna</a></p>
<div class="pills">{jump}</div>{sections}</div></section>{tg_box(cfg)}"""
        write(f"{slug(frm)}/index.html", f"Tanie loty {frm} – {len(items)} kierunków | {SITE_NAME}",
              f"Tanie loty {frm}: {len(items)} kierunków od {pln(items[0][1]['price'])}. "
              f"Europa, Azja, Ameryka – ceny aktualizowane codziennie.", body, 1)

    # --- listy: wydarzenia, miesiące, długość wyjazdu
    groups_meta = [
        ("event", "🎉 Wydarzenia", "Ferie, majówka, długie weekendy, święta"),
        ("month", "🗓 Miesiące", "Najtańsze loty w danym miesiącu"),
        ("length", "⏱ Na jak długo", "Weekend, tydzień albo dłuższy wyjazd"),
    ]
    tiles_by_kind = {"event": [], "month": [], "length": []}
    for key, lst in sorted(lists.items(), key=lambda x: (x[1]["kind"], x[1]["sort"])):
        path = list_path(key, lst)
        cheapest = min(i["t"]["price"] for i in lst["items"])
        sub = lst.get("sub", "")
        tiles_by_kind[lst["kind"]].append((path.replace("index.html", ""), lst["emoji"], lst["name"],
                                           (sub + " · " if sub else "") + f"od {pln(cheapest)}"))
        cards = "".join(route_card(cfg, i["o"], i["d"], i["t"], link_for(i["t"]),
                                   href="../../" + route_path(i["o"], i["d"]).replace("index.html", ""))
                        for i in lst["items"])
        if lst["kind"] == "event":
            h1, lead = f"Tanie loty: {lst['name']}", "Najtańsze loty w obie strony w tym terminie"
            desc = f"Najtańsze loty na {lst['name']} z Polski – {len(lst['items'])} kierunków, aktualizowane codziennie."
        elif lst["kind"] == "month":
            h1, lead = f"Tanie loty – {lst['name']}", "Najtańsze kierunki z wylotem w tym miesiącu"
            desc = f"Tanie loty z Polski – {lst['name']}: {len(lst['items'])} najtańszych kierunków w obie strony."
        else:
            h1, lead = f"Tanie loty: {lst['name']}", lst.get("sub", "")
            desc = f"Tanie loty na {lst['name'].lower()} z Polski – najtańsze kierunki, aktualizowane codziennie."
        body = f"""<div class="hero"><div class="wrap"><h1>{esc(lst['emoji'])} {esc(h1)}</h1>
<p>{esc(lead)}</p></div></div>
<section><div class="wrap"><p class="crumbs"><a href="../../">Strona główna</a> › <a href="../../kiedy/">Kiedy?</a></p>
<div class="grid">{cards}</div></div></section>{airhelp_box(cfg)}{tg_box(cfg)}"""
        write(path, f"{h1} | {SITE_NAME}", desc, body, 2)

    def tile(href, icon, title, sub):
        return (f'<a class="tile" href="{href}"><span class="ti">{icon}</span>'
                f'<span><b>{esc(title)}</b><br><span class="note">{esc(sub)}</span></span></a>')

    def kiedy_html(prefix):
        html_ = ""
        for kind, title, note in groups_meta:
            if tiles_by_kind[kind]:
                html_ += (f'<h3 style="margin:18px 0 6px">{title}</h3><p class="note" style="margin:0 0 10px">{note}</p>'
                          '<div class="tiles">' + "".join(tile(prefix + h, ic, n, sb)
                                                       for h, ic, n, sb in tiles_by_kind[kind]) + "</div>")
        return html_ or "<p>Wkrótce pierwsze zestawienia.</p>"

    body = f"""<div class="hero"><div class="wrap"><h1>🗓 Kiedy lecisz?</h1>
<p>Wybierz termin: wydarzenie, miesiąc albo długość wyjazdu</p></div></div>
<section><div class="wrap">{kiedy_html("../")}</div></section>{tg_box(cfg)}"""
    write("kiedy/index.html", f"Tanie loty – ferie, majówka, weekendy, miesiące | {SITE_NAME}",
          "Najtańsze loty na ferie, majówkę, weekend, tydzień lub dłużej – i w każdym miesiącu.", body, 1)
    # stare adresy -> przekierowanie
    for old, new in (("weekendy/index.html", "../jak-dlugo/weekend/"), ("wydarzenia/index.html", "../kiedy/")):
        f = out / old
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f'<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url={new}">'
                     f'<link rel="canonical" href="{new}"><a href="{new}">Przejdź dalej</a>', encoding="utf-8")


    # --- wyszukiwarka (/szukaj/) + dane w JSON
    pool = cfg.get("pool") or []
    today_iso = date.today().isoformat()
    dest_info, rows = {}, []
    for o, d, t in pool:
        dep, ret = (t.get("departure_at") or "")[:10], (t.get("return_at") or "")[:10]
        if not dep or dep < today_iso or not t.get("link"):
            continue
        rows.append([o, d, dep, ret, int(round(t["price"])), t.get("transfers") or 0,
                     (t.get("link") or "").split("?")[0], round(cfg["disc"](o, d, t) * 100)])
        if d not in dest_info:
            dest_info[d] = [city(d), cfg["name_en"](d), cfg["geo_country"](d) or "",
                            cfg["region"](d) or "Inne"]
    page_paths = {f"{o}-{d}": route_path(o, d).replace("index.html", "") for (o, d) in cheapest_by_route}
    ev_data = [{"k": f"ev:{l['tag']}-{l['dep'][0]}", "n": l["name"], "e": l["emoji"],
                "dep": l["dep"], "ret": l["ret"]}
               for k, l in sorted(lists.items(), key=lambda x: x[1]["sort"]) if l["kind"] == "event"]
    months_data = sorted({r[2][:7] for r in rows})
    search_data = {
        "o": {o: [city(o), frm_of(o)] for o in origins},
        "d": dest_info, "ev": ev_data, "m": months_data, "t": rows, "p": page_paths,
        "tpl": cfg.get("link_tpl") or "", "kt": cfg.get("kiwi_tpl") or "", "mk": str(cfg.get("marker") or ""),
    }
    (out / "data").mkdir(exist_ok=True)
    (out / "data" / "search.json").write_text(json.dumps(search_data, ensure_ascii=False, separators=(",", ":")),
                                              encoding="utf-8")
    body = (SEARCH_HERO + SEARCH_BODY).replace("{TG}", esc(cfg["telegram"])).replace("__ROOT__", "../")
    body = body.replace("__SHOWN__", "60").replace("__QUICK__", quick_pills(lists))
    info_file = Path(__file__).resolve().parent / "dest_info.json"
    info = json.loads(info_file.read_text(encoding="utf-8")) if info_file.exists() else {}
    info = {k: v for k, v in info.items() if not k.startswith("_")}
    write("pomysl/index.html", f"Nie wiesz, dokąd lecieć? Quiz – pomysł na wyjazd | {SITE_NAME}",
          "Odpowiedz na 5 pytań: skąd, kiedy, na ile dni, budżet i czego szukasz – dobierzemy kierunek i najtańszy lot.",
          QUIZ_BODY.replace("__INFO__", json.dumps(info, ensure_ascii=False, separators=(",", ":"))), 1)
    write("szukaj/index.html", f"Wyszukiwarka tanich lotów – skąd, dokąd, kiedy | {SITE_NAME}",
          "Znajdź tani lot: wybierz miasto wylotu, cel podróży, termin (ferie, sylwester, weekend, miesiąc) i długość wyjazdu.",
          body, 1)

    # --- strona główna
    deals = history.get("deals_log", [])[-12:][::-1]
    deal_cards = "".join(route_card(cfg, x["o"], x["d"], x["t"], link_for(x["t"]),
                                    href=route_path(x["o"], x["d"]).replace("index.html", ""),
                                    drop=x.get("drop"))
                         for x in deals if (x["t"].get("departure_at") or "")[:10] >= date.today().isoformat())
    n_dest = len({d for (_o, d) in cheapest_by_route})
    # --- "Najtaniej z Polski w ciągu roku": dla każdego kierunku najtańszy lot z dowolnego
    #     polskiego lotniska w ciągu najbliższych 12 miesięcy, porównany z typową ceną
    typ = typical_prices(history)
    pl_origins = {o for o in origins if (cfg["geo_country"](o) or "").upper() == "PL"} or set(origins)
    best_pl = {}
    for (o, d), t in cheapest_by_route.items():
        if o in pl_origins and (d not in best_pl or t["price"] < best_pl[d][1]["price"]):
            best_pl[d] = (o, t)

    def pl_card(d, o, t):
        y, m = t["month"].split("-")
        usual = typ.get((o, d))
        hot = usual and t["price"] <= usual * (1 - float(os.environ.get("DROP", "0.30")))
        href = route_path(o, d).replace("index.html", "")
        return (f'<div class="card">{"<span class=deal>🔥 Hot – dużo taniej niż typowo</span>" if hot else ""}'
                f'<div class="route"><a class="rl" href="{href}">{esc(city(d))}</a>{flag(cfg, d)}</div>'
                f'<div class="price">{pln(t["price"])}</div>'
                f'<div class="meta">✈️ {esc(frm_of(o))} · 🗓 {MONTHS_NOM[int(m) - 1]} {y}</div>'
                + (f'<div class="meta">typowo ok. {pln(usual)} w ciągu roku</div>' if usual else "")
                + f'<a class="go" href="{esc(link_for(t))}" rel="nofollow sponsored">Sprawdź lot →</a></div>')
    ranked = sorted(best_pl.items(), key=lambda x: x[1][1]["price"] / (typ.get((x[1][0], x[0])) or x[1][1]["price"] * 1.0001))
    pl_html = "".join(pl_card(d, o, t) for d, (o, t) in ranked[:24])
    pl_section = (f'<section><div class="wrap"><h2>🇵🇱 Najtaniej z Polski w ciągu roku</h2>'
                  f'<p class="note">Najtańszy lot w obie strony z dowolnego polskiego lotniska w najbliższych 12 miesiącach. '
                  f'Na górze kierunki, gdzie cena jest najniższa w porównaniu z typową.</p>'
                  f'<div class="grid">{pl_html}</div></div></section>') if pl_html else ""
    ev_tiles = "".join(
        tile(f'?kiedy={esc(k)}#szukaj', l["emoji"], l["name"], f"od {pln(min(i['t']['price'] for i in l['items']))}")
        for k, l in sorted(lists.items(), key=lambda x: x[1]["sort"]) if l["kind"] == "event")
    origin_pills = "".join(f'<a href="{slug(frm_of(o))}/">✈️ Loty {esc(frm_of(o))}</a>' for o in origins)
    quick = "".join(f'<a href="?kiedy={esc(k)}#szukaj">{esc(l["emoji"])} {esc(l["name"])}</a>'
                    for k, l in sorted(lists.items(), key=lambda x: x[1]["sort"]) if l["kind"] == "event")
    quick_html = quick_pills(lists)
    search_part = SEARCH_BODY.replace("{TG}", esc(cfg["telegram"])).replace("__ROOT__", "")
    search_part = search_part.replace("__SHOWN__", "12").replace("__QUICK__", quick_html)
    search_part = search_part.replace('<section style="padding-top:0">', '<section style="padding-top:0" id="szukaj">', 1)
    body = f"""<div class="hero"><div class="wrap"><h1>Tanie loty z Polski – {SITE_NAME}</h1>
<p>{TAGLINE} · {n_dest} kierunków. Wybierz filtry i znajdź swój lot.</p></div></div>
{search_part}
{f'<section><div class="wrap"><h2>🔥 Najnowsze okazje</h2><div class="grid">{deal_cards}</div></div></section>' if deal_cards else ''}
{pl_section}
{airhelp_box(cfg)}
<section><div class="wrap"><h2>Loty z Twojego miasta</h2><div class="pills">{origin_pills}</div>
<div class="pills"><a href="kiedy/">🗓 Wszystkie terminy: miesiące, weekendy, wydarzenia</a></div></div></section>"""
    write("index.html", f"{SITE_NAME} – tanie loty z Polski, alerty i okazje",
          f"Tanie loty z Polski, Pragi, Berlina i okolic do {n_dest} kierunków. "
          "Okazje na ferie, majówkę, weekendy – ceny sprawdzane codziennie.", body, 0)

    # --- sitemap + robots
    base = cfg["site_url"].rstrip("/") + "/"
    today = date.today().isoformat()
    sm = "".join(f"<url><loc>{esc(base + u)}</loc><lastmod>{today}</lastmod></url>" for u in urls)
    (out / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>',
        encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n", encoding="utf-8")
    print(f"[strona] wygenerowano {len(urls)} stron w {out}/")
    return len(urls)
