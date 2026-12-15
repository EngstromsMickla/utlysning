"""Prövar den veckovisa bevakningen utan nätet, med påhittade svar från finansiärerna.
    python3 -m unittest discover -s test -p "test_*.py"
"""
import json, pathlib, shutil, sys, tempfile, unittest, urllib.error

ROT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROT / "scripts"))
import bevaka  # noqa: E402

IDAG = "2026-10-19"


def vinnova_omg(dnr, titel, stang, text="", publik=1, oppnar="2026-10-01T00:00:00"):
    return {"Diarienummer": dnr, "Titel": titel, "Oppningsdatum": oppnar, "Stangningsdatum": stang,
            "Publik": publik, "UppskattatBeslutsdatum": "2027-03-01T00:00:00", "SenastProjektstart": None,
            "WebTextLista": [{"TextID": 1, "TextSv": text}]}


class Natet:
    """Påhittat nät. Okända adresser svarar 404."""

    def __init__(self, sidor):
        self.sidor = sidor
        self.anrop = []

    def __call__(self, url):
        self.anrop.append(url)
        if url in self.sidor:
            return self.sidor[url]
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)


def lista_html(lankar, text=""):
    a = "".join(f'<a href="{u}">{n}</a>' for u, n in lankar)
    return f"<html><head><script>var x='2099-01-01';</script></head><body><main>{text}{a}</main></body></html>"


class Bevakning(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        shutil.copytree(ROT / "data", self.tmp / "data")
        (self.tmp / "bevakning").mkdir()
        shutil.copy(ROT / "bevakning/kallor.json", self.tmp / "bevakning/kallor.json")
        self._rot, self._bev = bevaka.ROT, bevaka.BEV
        bevaka.ROT, bevaka.BEV = self.tmp, self.tmp / "bevakning"

    def tearDown(self):
        bevaka.ROT, bevaka.BEV = self._rot, self._bev
        shutil.rmtree(self.tmp)

    def natet(self, vinnova, energi_lankar, eureka_text="Sista dag 26 januari 2027."):
        konf = json.loads((self.tmp / "bevakning/kallor.json").read_text())
        sidor = {
            "https://formas.se/robots.txt": "User-agent: *\nDisallow: /",
            "https://tillvaxtverket.se/robots.txt": "User-agent: *\nDisallow: /",
            konf["vinnova"]["api"] + "2026-08-20": json.dumps(vinnova),
            konf["vinnova"]["api"] + IDAG: json.dumps(vinnova),
            "https://www.energimyndigheten.se/utlysningar/": lista_html(energi_lankar),
        }
        for lista in konf["listor"]:
            sidor.setdefault(lista["url"], lista_html([], "Inga utlysningar just nu."))
        for f in (self.tmp / "data/poster").glob("*.json"):
            for k in json.loads(f.read_text())["kallor"]:
                sidor.setdefault(k["url"], lista_html([], "Sidan om utlysningen. 18 november 2026."))
        eureka = json.loads((self.tmp / "data/poster/vinnova-eureka-smart-call10.json").read_text())
        for k in eureka["kallor"]:
            if k["roll"] == "primar":
                sidor[k["url"]] = lista_html([], eureka_text)
        return Natet(sidor)

    def kor(self, natet, idag=IDAG):
        h = bevaka.Hamtare("test", hamta_ra=natet, paus=0)
        return bevaka.kor(idag, h)

    def test_forsta_korningen_sparar_utgangslage_och_foreslar_relevant_vinnova(self):
        vinnova = [
            vinnova_omg("2026-09999", "Energieffektiva byggnader 2026", "2027-02-01T14:00:00", "Om bebyggelse."),
            vinnova_omg("2026-08888", "Rymdteknik för satelliter", "2027-02-01T14:00:00", "Om rymden."),
            vinnova_omg("2020-00001", "Gammal utlysning om bygg", "2021-01-01T14:00:00"),
            vinnova_omg("2026-07777", "Intern bygg", "2027-02-01T14:00:00", publik=0),
        ]
        natet = self.natet(vinnova, [("/utlysningar/dut/", "DUT")])
        rapport, antal, fynd = self.kor(natet)
        self.assertTrue(fynd)
        self.assertIn("Energieffektiva byggnader 2026", rapport)
        self.assertNotIn("Rymdteknik", rapport)
        self.assertIn("1 nya ansökningsomgångar hos Vinnova utan träff", rapport)
        self.assertNotIn("Gammal utlysning", rapport)
        self.assertNotIn("Intern bygg", rapport)
        utkast = json.loads((self.tmp / "bevakning/forslag/vinnova-energieffektiva-byggnader-2026.json").read_text())
        self.assertEqual(utkast["diarienummer"], "2026-09999")
        self.assertEqual(utkast["tidpunkter"][1], {"typ": "sista_dag", "datum": "2027-02-01", "tid": "14:00"})
        self.assertIn("UTKAST", utkast["_utkast"])
        self.assertIn("första genomgången", rapport)
        # Formas läses aldrig. Hos Tillväxtverket läses bara sidorna de har gett skriftligt lov för.
        tillatna = {l["url"] for l in json.loads((self.tmp / "bevakning/kallor.json").read_text())["listor"] if l.get("tillstand")}
        self.assertTrue(tillatna)
        self.assertFalse(any("tillvaxtverket.se/" in u and not u.endswith("robots.txt") and u not in tillatna for u in natet.anrop))
        self.assertTrue(tillatna <= set(natet.anrop))
        self.assertIn("Tillväxtverket: utlysningar: första genomgången", rapport)
        self.assertFalse(any(u.startswith("https://formas.se/") and not u.endswith("robots.txt") for u in natet.anrop))
        self.assertIn("Tillväxtverket", rapport)

    def test_andra_korningen_rapporterar_bara_det_nya(self):
        vinnova = [vinnova_omg("2026-09999", "Energieffektiva byggnader 2026", "2027-02-01T14:00:00", "bebyggelse")]
        self.kor(self.natet(vinnova, [("/utlysningar/dut/", "DUT")]))
        natet = self.natet(vinnova, [("/utlysningar/dut/", "DUT"), ("/utlysningar/ny-cirkular-byggnad/", "Ny utlysning om cirkulär bygg")],
                           eureka_text="Sista dag 2 februari 2027.")
        rapport, antal, fynd = self.kor(natet, "2026-10-26")
        self.assertTrue(fynd)
        self.assertIn("Ny länk: [Ny utlysning om cirkulär bygg](https://www.energimyndigheten.se/utlysningar/ny-cirkular-byggnad/)", rapport)
        self.assertNotIn("Ny länk: [DUT]", rapport)
        self.assertNotIn("Energieffektiva byggnader 2026", rapport)  # redan föreslagen förra veckan
        self.assertIn("nya datum 2027-02-02", rapport)
        self.assertIn("borttagna datum 2027-01-26", rapport)

    def test_inget_nytt_ger_inget_fynd(self):
        natet = self.natet([], [])
        self.kor(natet)
        rapport, antal, fynd = self.kor(self.natet([], []), "2026-10-26")
        self.assertEqual(antal, 0)
        self.assertFalse(fynd)

    def test_status_rattas_nar_sista_dag_passerat(self):
        self.kor(self.natet([], []), "2026-11-20")
        dut = json.loads((self.tmp / "data/poster/dut-call-2026.json").read_text())
        self.assertEqual(dut["status"], "oppen")  # steg två 2027-04-15 återstår
        energi = json.loads((self.tmp / "data/poster/energimyndigheten-energieffektiv-bebyggelse-2026.json").read_text())
        self.assertEqual(energi["status"], "stangd")
        text = (self.tmp / "data/poster/energimyndigheten-energieffektiv-bebyggelse-2026.json").read_text()
        self.assertIn('\n\n  "kallor"', text)  # filens övriga formatering lämnas orörd

    def test_andrat_datum_hos_vinnova_for_kand_post(self):
        vinnova = [vinnova_omg("2026-01106", "Eureka SMART Call 10", "2027-02-09T11:00:00")]
        rapport, antal, fynd = self.kor(self.natet(vinnova, []))
        self.assertIn("Vinnova anger sista dag 2027-02-09", rapport)

    def test_checklista_for_hand_varannan_vecka(self):
        rapport, _, _ = self.kor(self.natet([], []))
        self.assertIn("- [ ] **Formas**", rapport)
        self.assertIn("Finns i radarn: Driving Urban Transitions 2026", rapport)  # Formas är partner
        self.assertNotIn("- [ ] **Tillväxtverket**", rapport)  # läses automatiskt med tillstånd
        rapport, antal, fynd = self.kor(self.natet([], []), "2026-10-26")
        self.assertNotIn("- [ ] **Formas**", rapport)
        self.assertIn("Nästa påminnelse om Formas: 2026-11-02", rapport)
        rapport, antal, fynd = self.kor(self.natet([], []), "2026-11-02")
        self.assertIn("- [ ] **Formas**", rapport)
        self.assertNotIn("- [ ] **Horisont Europa**", rapport)  # var fjärde vecka
        self.assertTrue(fynd)

    def test_sista_dag_flyttas_automatiskt_i_post_med_ett_steg(self):
        vinnova = [vinnova_omg("2026-02019", "Industriell flexibel energistyrning", "2027-01-26T15:00:00")]
        rapport, antal, fynd = self.kor(self.natet(vinnova, []))
        self.assertTrue(fynd)
        gjort = rapport.split("## Gjort")[1].split("## Frågor")[0]
        self.assertIn("sista dag flyttad från 2027-01-19 till 2027-01-26 kl. 15:00", gjort)
        fil = self.tmp / "data/poster/vinnova-industriell-flexibel-energistyrning-2026.json"
        post = json.loads(fil.read_text())
        sista = [t for t in post["tidpunkter"] if t["typ"] == "sista_dag"]
        self.assertEqual(sista, [{"typ": "sista_dag", "datum": "2027-01-26", "tid": "15:00"}])
        self.assertEqual(post["kontroll"]["senast"], IDAG)
        self.assertIn('\n\n  "kallor"', fil.read_text())  # övrig formatering orörd

    def test_post_med_flera_steg_blir_en_fraga(self):
        vinnova = [vinnova_omg("2026-01106", "Eureka SMART Call 10", "2027-02-09T11:00:00")]
        rapport, antal, fynd = self.kor(self.natet(vinnova, []))
        fragor = rapport.split("## Frågor")[1]
        self.assertIn("Vinnova anger sista dag 2027-02-09", fragor)
        post = json.loads((self.tmp / "data/poster/vinnova-eureka-smart-call10.json").read_text())
        self.assertIn("2027-01-26", [t["datum"] for t in post["tidpunkter"]])

    def gor_kommande(self, pid="vinnova-omstallningslabb-2026"):
        """Gör om en post till en planerad utlysning utan sista dag, som den såg ut innan den öppnade."""
        fil = self.tmp / f"data/poster/{pid}.json"
        post = json.loads(fil.read_text())
        post["status"] = "kommande"
        post["tidpunkter"] = [{"typ": "oppnar", "datum": "2026-12-01", "preliminar": True, "beskrivning": "i december 2026"}]
        fil.write_text(json.dumps(post, ensure_ascii=False, indent=2))

    def test_preliminart_oppningsdatum_andrar_inte_status(self):
        self.gor_kommande()
        self.kor(self.natet([], []), "2026-12-07")
        post = json.loads((self.tmp / "data/poster/vinnova-omstallningslabb-2026.json").read_text())
        self.assertEqual(post["status"], "kommande")

    def test_kommande_post_far_datum_blir_fraga(self):
        self.gor_kommande()
        vinnova = [vinnova_omg("2026-04251", "Innovationsprojekt i omställningslabb", "2027-03-10T14:00:00")]
        rapport, antal, fynd = self.kor(self.natet(vinnova, []))
        fragor = rapport.split("## Frågor")[1]
        self.assertIn("Vinnova anger nu sista dag 2027-03-10", fragor)

    def test_nyckelord_traffar_ordborjan(self):
        self.assertEqual(bevaka.relevant("Byggnader och ombyggnad", ["bygg"]), ["bygg"])
        self.assertEqual(bevaka.relevant("Ett tidigt stadium", ["staden", "stads"]), [])

    def test_datum_hittas_i_svensk_och_iso_form(self):
        self.assertEqual(bevaka.hitta_datum("Senast 4 november 2026 eller 2027-01-12. Ogiltigt 2026-02-31."),
                         ["2026-11-04", "2027-01-12"])

    def test_skriftligt_tillstand_galler_bara_exakt_adress(self):
        natet = Natet({"https://exempel.se/robots.txt": "User-agent: *\nDisallow: /",
                       "https://exempel.se/utlysningar": "<p>ok</p>", "https://exempel.se/annat": "<p>nej</p>"})
        h = bevaka.Hamtare("test", hamta_ra=natet, paus=0, tillatna=["https://exempel.se/utlysningar"])
        self.assertEqual(h.hamta("https://exempel.se/utlysningar"), ("<p>ok</p>", None))
        text, fel = h.hamta("https://exempel.se/annat")
        self.assertIsNone(text)
        self.assertIn("robots.txt", fel)

    def test_sidnumrering_raknas_inte_som_ny_utlysning(self):
        self.assertTrue(bevaka.ar_sidnumrering("https://x.se/utlysningar.html?page12_2a2=9", "9"))
        self.assertTrue(bevaka.ar_sidnumrering("https://x.se/utlysningar?page=2", "Nästa"))
        self.assertFalse(bevaka.ar_sidnumrering("https://x.se/utlysningar/vatten.12702.html", "Främja tillgång till vatten"))

    def test_robots_fel_tolkas_som_forbud(self):
        def trasigt(url):
            raise urllib.error.HTTPError(url, 500, "fel", {}, None)
        h = bevaka.Hamtare("test", hamta_ra=trasigt, paus=0)
        text, fel = h.hamta("https://exempel.se/sida")
        self.assertIsNone(text)
        self.assertIn("robots.txt", fel)


if __name__ == "__main__":
    unittest.main()
