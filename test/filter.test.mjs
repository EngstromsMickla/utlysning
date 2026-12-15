// Kör: node --test test/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { bedomPost, filtrera } from "../publik/filter.js";

const poster = readdirSync("data/poster").map((f) => JSON.parse(readFileSync(`data/poster/${f}`, "utf8")));
const post = (id) => poster.find((p) => p.id === id);
const IDAG = "2026-10-14";

test("byggföretag i Västra Götaland med svenska partner", () => {
  const svar = { organisationstyp: "foretag", foretagsstorlek: "medel", lan: "vastra_gotaland",
    sektor: ["bygg_fastighet"], mognad: "fou", bidragsbehov: "0_5_till_2",
    tidshorisont: "1_till_3_man", partners: "svenska", branschorganisation: ["byggforetagen"] };
  const sbuf = bedomPost(post("sbuf-projektbidrag"), svar, IDAG);
  assert.equal(sbuf.utfall, "kanske");          // allt passar utom tiden: 4 nov hinns inte, 2027 ej publicerat
  assert.ok(sbuf.skal.filter((s) => s.fraga !== "tidshorisont").every((s) => s.utfall === "passar"));
  const eureka = bedomPost(post("vinnova-eureka-smart-call10"), svar, IDAG);
  assert.equal(eureka.utfall, "kanske");        // saknar internationell partner, sektor kanske
  const tvv = bedomPost(post("tillvaxtverket-vagvisare"), svar, IDAG);
  const ris = tvv.vagar.find((v) => v.id === "regionalt-investeringsstod");
  assert.equal(ris.utfall, "passar_inte");      // stödet gäller investering, inte FoU
  const rf = tvv.vagar.find((v) => v.id === "regionalfonden");
  assert.equal(rf.fordelning.namn, "Västsverige");
});

test("SBUF: inlämning om mer än en månad ger kanske när 2027 inte är publicerat", () => {
  const r = bedomPost(post("sbuf-projektbidrag"), { tidshorisont: "1_till_3_man" }, IDAG);
  const tid = r.skal.find((s) => s.fraga === "tidshorisont");
  // 4 nov ligger 21 dagar bort; 30 dagar krävs.
  assert.equal(tid.utfall, "kanske");
});

test("Eureka: kommun som vill skala upp utfaller passar_inte", () => {
  const r = bedomPost(post("vinnova-eureka-smart-call10"),
    { organisationstyp: "kommun_region", mognad: "implementering" }, IDAG);
  assert.equal(r.utfall, "passar_inte");
  assert.match(r.skal.find((s) => s.fraga === "mognad").text, /Införande/);
});

test("Eureka: över sex månader är för sent för projektskissen", () => {
  const r = bedomPost(post("vinnova-eureka-smart-call10"), { tidshorisont: "over_6_man" }, IDAG);
  assert.equal(r.utfall, "passar_inte");
});

test("vet_ej ger aldrig passar_inte", () => {
  const svar = { organisationstyp: "vet_ej", foretagsstorlek: "vet_ej", mognad: "vet_ej",
    bidragsbehov: "vet_ej", partners: "vet_ej", tidshorisont: "vet_ej", branschorganisation: ["vet_ej"] };
  for (const p of poster.filter((p) => p.typ !== "vagvisare")) {
    assert.notEqual(bedomPost(p, svar, IDAG).utfall, "passar_inte", p.id);
  }
});

test("flerval: bästa svaret räknas", () => {
  const r = bedomPost(post("sbuf-projektbidrag"), { sektor: ["halsa", "bygg_fastighet"] }, IDAG);
  assert.equal(r.utfall, "passar");
});

test("Eureka: ensam på idéstadiet faller bort via kombinationsregel", () => {
  const r = bedomPost(post("vinnova-eureka-smart-call10"), { partners: "ensam", mognad: "ide" }, IDAG);
  assert.equal(r.utfall, "passar_inte");
  assert.ok(r.skal.some((s) => s.fraga === "kombination"));
});

test("Eureka: hälsa utan tillverkning faller bort", () => {
  const r = bedomPost(post("vinnova-eureka-smart-call10"), { sektor: ["halsa"] }, IDAG);
  assert.equal(r.utfall, "passar_inte");
});

test("privatperson faller bort och får förklaring", () => {
  const { bortfallna } = filtrera(poster, { organisationstyp: "privatperson" }, IDAG);
  assert.ok(bortfallna.some((b) => b.post.id === "vinnova-eureka-smart-call10"));
});

test("stort företag i Norrbotten som ska investera: investeringsstöd värt att undersöka", () => {
  const r = bedomPost(post("tillvaxtverket-vagvisare"),
    { organisationstyp: "foretag", foretagsstorlek: "stor", lan: "norrbotten", mognad: "implementering" }, IDAG);
  assert.equal(r.vagar.find((v) => v.id === "regionalt-investeringsstod").utfall, "kanske");
  assert.equal(r.vagar.find((v) => v.id === "regionala-foretagsstod").utfall, "passar_inte");
});

test("resultat: egen produkt utesluter SBUF men passar Eureka", () => {
  assert.equal(bedomPost(post("sbuf-projektbidrag"), { resultat: "egen_produkt" }, IDAG).utfall, "passar_inte");
  assert.equal(bedomPost(post("vinnova-eureka-smart-call10"), { resultat: "egen_produkt" }, IDAG).utfall, "passar");
});

test("nya poster: kommun med bygg och svenska partner", () => {
  const svar = { organisationstyp: "kommun_region", lan: "stockholm", sektor: ["bygg_fastighet"],
    mognad: "fou", bidragsbehov: "2_till_5", tidshorisont: "1_till_3_man", partners: "svenska" };
  assert.equal(bedomPost(post("energimyndigheten-energieffektiv-bebyggelse-2026"), svar, IDAG).utfall, "passar");
  assert.equal(bedomPost(post("dut-call-2026"), svar, IDAG).utfall, "kanske");      // saknar partner i andra länder
  assert.equal(bedomPost(post("vinnova-innovativa-startups-2026"), svar, IDAG).utfall, "passar_inte");
});

test("DUT: ensam sökande passar inte", () => {
  const r = bedomPost(post("dut-call-2026"), { partners: "ensam" }, IDAG);
  assert.equal(r.utfall, "passar_inte");
});

test("Innovativa startups: mikroföretag med idé passar, stort företag passar inte", () => {
  const p = post("vinnova-innovativa-startups-2026");
  const bas = { organisationstyp: "foretag", mognad: "ide", resultat: "egen_produkt", bidragsbehov: "under_0_5", tidshorisont: "1_till_3_man" };
  assert.equal(bedomPost(p, { ...bas, foretagsstorlek: "mikro" }, IDAG).utfall, "passar");
  assert.equal(bedomPost(p, { ...bas, foretagsstorlek: "stor" }, IDAG).utfall, "passar_inte");
});

test("utlysning vars sista dag passerat passar inte", () => {
  const r = bedomPost(post("energimyndigheten-energieffektiv-bebyggelse-2026"), {}, "2026-12-01");
  assert.equal(r.utfall, "passar_inte");
});

test("Vinnova energistyrning: industriföretag med partner passar, ensam idé passar inte", () => {
  const p = post("vinnova-industriell-flexibel-energistyrning-2026");
  const bas = { organisationstyp: "foretag", sektor: ["tillverkning"], mognad: "fou", bidragsbehov: "2_till_5", tidshorisont: "1_till_3_man", partners: "svenska" };
  assert.equal(bedomPost(p, bas, IDAG).utfall, "passar");
  assert.equal(bedomPost(p, { ...bas, sektor: ["bygg_fastighet"] }, IDAG).utfall, "kanske");
  assert.equal(bedomPost(p, { ...bas, partners: "ensam", mognad: "ide" }, IDAG).utfall, "passar_inte");
});

test("Formas Effekt: forskare med partner passar, företag utan partner passar inte", () => {
  const p = post("formas-effekt-2026");
  const bas = { organisationstyp: "universitet_hogskola", sektor: ["bygg_fastighet"], mognad: "test_demo", resultat: "oppet", bidragsbehov: "0_5_till_2", tidshorisont: "1_till_3_man", partners: "svenska" };
  assert.equal(bedomPost(p, bas, IDAG).utfall, "passar");
  assert.equal(bedomPost(p, { ...bas, organisationstyp: "foretag", partners: "ensam" }, IDAG).utfall, "passar_inte");
  assert.equal(bedomPost(p, { ...bas, bidragsbehov: "5_till_20" }, IDAG).utfall, "passar_inte");
});

test("Kommande utlysning utan sista dag blir kanske, inte passar inte", () => {
  // En planerad utlysning utan sista dag, byggd ur en verklig post.
  const p = { ...post("vinnova-omstallningslabb-2026"), status: "kommande",
    tidpunkter: [{ typ: "oppnar", datum: "2026-12-01", preliminar: true, beskrivning: "i december 2026" }] };
  const r = bedomPost(p, { organisationstyp: "kommun_region", sektor: ["bygg_fastighet"], mognad: "test_demo", bidragsbehov: "2_till_5", tidshorisont: "1_till_3_man", partners: "svenska" }, IDAG);
  assert.equal(r.utfall, "kanske");
  assert.equal(bedomPost(p, { partners: "ensam" }, IDAG).utfall, "passar_inte");
});

test("Labbsamordnare: en aktör passar, stora belopp passar inte", () => {
  const p = post("vinnova-labbsamordnare-omstallningslabb-2026");
  assert.equal(bedomPost(p, { organisationstyp: "foretag", partners: "ensam", bidragsbehov: "0_5_till_2", sektor: ["bygg_fastighet"] }, IDAG).utfall, "passar");
  assert.equal(bedomPost(p, { bidragsbehov: "5_till_20" }, IDAG).utfall, "passar_inte");
});
