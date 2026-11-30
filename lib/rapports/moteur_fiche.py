# -*- coding: utf-8 -*-
"""
Moteur « Fiche technique » : détail d'un devis référence par référence.

    render(data, pdf_path, dossier)

`data` (JSON) :
  titre, devis, date, client, objet, pied, mention, intro, nom_logo
  logo                      fichier image, relatif à `dossier` (facultatif)
  resume                    [[poste, repère, désignation, référence], ...]
  postes : [{ titre, refs : [{
      num, titre, titre_suite, repere, ref,
      codes   : [[code, rubrique, signification], ...]
      carac   : [[caractéristique, valeur], ...]
      carac_titre
      figures : [{ titre, images : [fichier, ...], poids }]
      hauteur : hauteur souhaitée des schémas, en points
      legende : texte sous les schémas (balises <b>, <br/>)
      source  : ligne « Source constructeur : … »
  }]}]

Mise en page : charte du devis (bleu #1E3A5F, bandeau de pied, police Carlito).
Une référence commence en haut de page dès qu'elle porte des caractéristiques ou
des schémas ; ceux-ci suivent le tableau des codes s'il reste la place, sinon ils
passent sur la page suivante sous un titre de suite. Les schémas ne sont jamais
coupés : leur hauteur se réduit jusqu'à HMIN, puis ils changent de page.
"""
import os
import re
from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, Frame, Image, PageBreak, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

ICI = os.path.dirname(os.path.abspath(__file__))

BLEU = HexColor("#1E3A5F")
GRIS_BANDE = HexColor("#EEF2F7")
BLEU_CLAIR = HexColor("#E8EEF5")
LIGNE = HexColor("#E2E6EC")
ZEBRE = HexColor("#F8FAFC")
GRIS_TXT = HexColor("#64748B")
NOIR = HexColor("#111111")
GRIS_FONCE = HexColor("#333333")
W, H = 594.96, 841.92
MG, MD = 33.75, 561.8
LARG = MD - MG
HAUT, BAS = 95.0, 756.0          # zone de texte, mesurée depuis le haut de la page
HPAGE = BAS - HAUT
HMIN = 96.0                      # hauteur minimale d'un schéma avant de changer de page
HDEF = 200.0                     # hauteur d'un schéma quand la fiche n'en demande pas


def _polices():
    if "FT" in pdfmetrics.getRegisteredFontNames():
        return
    d = next((p for p in (os.path.join(ICI, "fonts"), os.path.join(ICI, "assets", "fonts"))
              if os.path.exists(os.path.join(p, "Carlito-Regular.ttf"))), None)
    if d is None:
        raise RuntimeError("Polices Carlito introuvables")
    for nom, f in (("FT", "Regular"), ("FT-B", "Bold"), ("FT-I", "Italic"), ("FT-BI", "BoldItalic")):
        pdfmetrics.registerFont(TTFont(nom, os.path.join(d, "Carlito-%s.ttf" % f)))
    pdfmetrics.registerFontFamily("FT", normal="FT", bold="FT-B", italic="FT-I", boldItalic="FT-BI")


def _st(nom, **kw):
    base = dict(fontName="FT", fontSize=9, leading=11, textColor=NOIR)
    base.update(kw)
    return ParagraphStyle(nom, **base)


def _styles():
    return dict(
        txt=_st("txt"),
        code=_st("code", fontName="FT-B", fontSize=9.5, textColor=BLEU),
        rub=_st("rub", textColor=GRIS_FONCE),
        th=_st("th", fontName="FT-B", fontSize=8.6, textColor=white),
        thc=_st("thc", fontName="FT-B", fontSize=8.6, textColor=BLEU),
        k=_st("k", fontName="FT-B", fontSize=8.8, textColor=GRIS_FONCE),
        src=_st("src", fontName="FT-I", fontSize=7.5, leading=9, textColor=GRIS_TXT),
        leg=_st("leg", fontSize=8, leading=10, textColor=GRIS_FONCE),
        cap=_st("cap", fontName="FT-B", fontSize=8.2, leading=10, textColor=BLEU, alignment=TA_CENTER),
        intro=_st("intro", fontSize=9.4, leading=12),
        ref=_st("ref", fontName="FT-B", fontSize=12, leading=14, textColor=BLEU, alignment=TA_CENTER),
        seg=_st("seg", fontSize=8, leading=10, textColor=GRIS_TXT, alignment=TA_CENTER),
        poste=_st("poste", fontName="FT-B", fontSize=9.6, leading=12, textColor=white),
        sous=_st("sous", fontName="FT-B", fontSize=9.4, leading=12, textColor=BLEU),
        sc=_st("sc", fontName="FT-B", fontSize=9.4, leading=12, textColor=BLEU, alignment=2),
    )


def esc(s):
    return str("" if s is None else s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def riche(s):
    """Texte de légende : seules les balises <b>, <i> et <br/> sont gardées."""
    t = esc(s)
    for a in ("b", "i"):
        t = t.replace("&lt;%s&gt;" % a, "<%s>" % a).replace("&lt;/%s&gt;" % a, "</%s>" % a)
    t = t.replace("&lt;br/&gt;", "<br/>").replace("&lt;br&gt;", "<br/>").replace("\n", "<br/>")
    return re.sub(r" {2,}", u"   ", t)


def _haut(f, larg=LARG):
    return f.wrap(larg, 100000)[1]


# ------------------------------------------------------------------ blocs
def _bandeau_poste(S, titre):
    t = Table([[Paragraph(esc(titre), S["poste"])]], colWidths=[LARG], rowHeights=[19.5])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), BLEU), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    return t


def _sous_titre(S, titre, repere):
    wr = 150 if len(str(repere or "")) > 16 else 110
    t = Table([[Paragraph(esc(titre), S["sous"]), Paragraph(esc(repere or ""), S["sc"])]],
              colWidths=[LARG - wr, wr], rowHeights=[19])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), BLEU_CLAIR), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8)]))
    return t


def _bloc_reference(S, ref, codes):
    lignes = [[Paragraph(esc(ref), S["ref"])]]
    if codes:
        lignes.append([Paragraph(esc("  ·  ".join(str(c[0]) for c in codes)), S["seg"])])
    t = Table(lignes, colWidths=[LARG])
    st = [("TOPPADDING", (0, 0), (-1, 0), 7), ("BOTTOMPADDING", (0, 0), (-1, 0), 1)]
    if codes:
        st += [("TOPPADDING", (0, 1), (-1, 1), 1), ("BOTTOMPADDING", (0, 1), (-1, 1), 6)]
    else:
        st += [("BOTTOMPADDING", (0, 0), (-1, 0), 6)]
    t.setStyle(TableStyle(st))
    return t


def _table_codes(S, codes):
    data = [[Paragraph("CODE", S["th"]), Paragraph("RUBRIQUE", S["th"]), Paragraph("SIGNIFICATION", S["th"])]]
    for c in codes:
        data.append([Paragraph(esc(c[0]), S["code"]), Paragraph(esc(c[1]), S["rub"]), Paragraph(esc(c[2]), S["txt"])])
    t = Table(data, colWidths=[50, 132, LARG - 182], repeatRows=1)
    st = [("BACKGROUND", (0, 0), (-1, 0), BLEU), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
          ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6),
          ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
          ("LINEBELOW", (0, 1), (-1, -1), 0.5, LIGNE)]
    for i in range(2, len(data), 2):
        st.append(("BACKGROUND", (0, i), (-1, i), ZEBRE))
    t.setStyle(TableStyle(st))
    return t


def _table_carac(S, lignes, titre):
    data = [[Paragraph(esc(titre or "CARACTÉRISTIQUES PRINCIPALES"), S["thc"]), ""]]
    for k, v in lignes:
        data.append([Paragraph(esc(k), S["k"]), Paragraph(esc(v), S["txt"])])
    t = Table(data, colWidths=[165, LARG - 165], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BLEU_CLAIR), ("SPAN", (0, 0), (-1, 0)),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.4),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                           ("LINEBELOW", (0, 1), (-1, -1), 0.5, LIGNE)]))
    return t


def _image(chemin, larg, haut):
    iw, ih = ImageReader(chemin).getSize()
    r = iw / float(ih)
    if larg / float(haut) > r:
        larg = haut * r
    else:
        haut = larg / r
    return Image(chemin, width=larg, height=haut)


def _figures(S, figs, dossier, haut):
    """Cadre des schémas : une colonne par figure, largeur selon son poids."""
    poids = [float(f.get("poids") or max(1, len(f.get("images") or []))) for f in figs]
    tot = sum(poids)
    cols = [LARG * p / tot for p in poids]
    titres, cellules = [], []
    for f, wc in zip(figs, cols):
        titres.append(Paragraph(esc(f.get("titre") or ""), S["cap"]))
        imgs = [os.path.join(dossier, i) for i in (f.get("images") or [])]
        if len(imgs) == 1:
            cellules.append(_image(imgs[0], wc - 16, haut))
        elif imgs:
            wi = wc / len(imgs)
            cellules.append(Table([[_image(i, wi - 12, haut) for i in imgs]], colWidths=[wi] * len(imgs),
                                  style=[("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                         ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        else:
            cellules.append("")
    t = Table([titres, cellules], colWidths=cols, rowHeights=[None, haut + 12])
    t.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("BOX", (0, 0), (-1, -1), 0.5, LIGNE), ("INNERGRID", (0, 0), (-1, -1), 0.5, LIGNE),
                           ("BACKGROUND", (0, 0), (-1, 0), BLEU_CLAIR),
                           ("TOPPADDING", (0, 1), (-1, 1), 0), ("BOTTOMPADDING", (0, 1), (-1, 1), 0)]))
    t.splitByRow = 0
    return t


# ------------------------------------------------------------------ pages
class _Canevas(rl_canvas.Canvas):
    """Deux passes pour « Page X / Y »."""

    def __init__(self, *a, **k):
        rl_canvas.Canvas.__init__(self, *a, **k)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        n = len(self._pages)
        for etat in self._pages:
            self.__dict__.update(etat)
            self.setFont("FT", 7.5)
            self.setFillColor(GRIS_TXT)
            self.drawRightString(556.1, H - 828.2, "Page %d / %d" % (self._pageNumber, n))
            rl_canvas.Canvas.showPage(self)
        rl_canvas.Canvas.save(self)


def _decor(data, logo):
    def dessiner(c, doc):
        c.saveState()
        if logo:
            iw, ih = ImageReader(logo).getSize()
            lw = min(102.0, 37.5 * iw / float(ih))
            c.drawImage(logo, 33.75 + (102.0 - lw) / 2, H - 66, width=lw, height=lw * ih / float(iw), mask="auto")
        nom = data.get("nom_logo", "CALINSTRUM")
        c.setFillColor(BLEU)
        if nom:
            c.setFont("FT-B", 9.8)
            c.drawString(53.9, H - 77.6, nom, charSpace=0.75)
        c.setFont("FT-B", 13.5)
        c.drawRightString(MD, H - 61.3, data.get("titre") or "FICHE TECHNIQUE")
        c.setFont("FT", 7.5)
        c.setFillColor(HexColor("#555555"))
        sous = "  ·  ".join(x for x in (("Devis N° " + data["devis"]) if data.get("devis") else "",
                                        ("Le : " + data["date"]) if data.get("date") else "") if x)
        c.drawRightString(MD, H - 74.2, sous)
        c.setFillColor(BLEU)
        c.rect(MG, H - 87, LARG, 1.5, stroke=0, fill=1)
        c.rect(MG, H - 780, LARG, 15.8, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont("FT", 6.8)
        c.drawCentredString(W / 2, H - 774.6, data.get("pied") or "")
        c.setFillColor(GRIS_TXT)
        c.setFont("FT-I", 7)
        c.drawCentredString(W / 2, H - 827.5, data.get("mention") or "")
        if doc.page == 1:
            c.setFillColor(GRIS_BANDE)
            c.rect(MG, H - 128.2, LARG, 30.7, stroke=0, fill=1)
            for x, lab, val, gras, maxw in ((40.5, "DEVIS N°", data.get("devis"), True, 100),
                                            (150, "CLIENT", data.get("client"), False, 200),
                                            (360, "OBJET", data.get("objet"), False, MD - 368)):
                val = str(val or "")
                police = "FT-B" if gras else "FT"
                while len(val) > 4 and pdfmetrics.stringWidth(val, police, 9) > maxw:
                    val = val[:-2].rstrip() + "…"
                c.setFillColor(GRIS_TXT)
                c.setFont("FT-B", 7.9)
                c.drawString(x, H - 110.4, lab)
                c.setFillColor(NOIR)
                c.setFont(police, 9)
                c.drawString(x, H - 121, val)
        c.restoreState()
    return dessiner


# ------------------------------------------------------------------ rendu
def render(data, pdf_path, dossier="."):
    _polices()
    S = _styles()
    logo = os.path.join(dossier, data["logo"]) if data.get("logo") else None
    if logo and not os.path.exists(logo):
        logo = None
    E = []
    etat = {"y": 0.0}           # hauteur déjà prise sur la page en cours

    def poser(f, h=None):
        E.append(f)
        etat["y"] += _haut(f) if h is None else h

    def page():
        if etat["y"] > 0:
            E.append(PageBreak())
            etat["y"] = 0.0

    def reste():
        return HPAGE - etat["y"]

    # --- page 1 : bandeau d'identification (dessiné par le décor), phrase, récapitulatif
    poser(Spacer(1, 40), 40)
    if data.get("intro"):
        poser(Paragraph(esc(data["intro"]), S["intro"]))
        poser(Spacer(1, 6), 6)
    resume = data.get("resume") or []
    if resume:
        rec = [[Paragraph(x, S["th"]) for x in ("POSTE", "REPÈRE", "DÉSIGNATION", "RÉFÉRENCE")]]
        for r in resume:
            rec.append([Paragraph(esc(r[0]), S["txt"]), Paragraph(esc(r[1]), S["txt"]), Paragraph(esc(r[2]), S["txt"]),
                        Paragraph("<br/>".join(esc(x) for x in str(r[3]).split("\n")), S["txt"])])
        t = Table(rec, colWidths=[38, 78, 234, LARG - 350], repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BLEU), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("LINEBELOW", (0, 1), (-1, -1), 0.5, LIGNE)]))
        poser(t)
        poser(Spacer(1, 12), 12)

    premiere = True
    for p in data.get("postes") or []:
        bandeau_pose = False
        for r in p.get("refs") or []:
            codes = r.get("codes") or []
            carac = r.get("carac") or []
            figs = [f for f in (r.get("figures") or []) if f.get("images")]
            num = (str(r.get("num")) + " · ") if r.get("num") else ""
            tete = [_sous_titre(S, num + (r.get("titre") or "").upper(), r.get("repere")),
                    _bloc_reference(S, r.get("ref") or "", codes)]
            if codes:
                tete.append(_table_codes(S, codes))
            h_bandeau = 19.5 if p.get("titre") else 0
            h_tete = sum(_haut(f) for f in tete)
            riche_ = bool(carac or figs)
            # Où commencer : une référence « riche » ouvre une page (sauf la première, qui suit le récapitulatif) ;
            # une référence simple suit la précédente tant qu'elle tient entière.
            if not premiere:
                if riche_ or h_bandeau + h_tete + 12 > reste():
                    page()
                else:
                    poser(Spacer(1, 12), 12)
            elif h_bandeau + h_tete > reste() and h_bandeau + h_tete <= HPAGE:
                page()
            if p.get("titre") and (not bandeau_pose or etat["y"] == 0):
                poser(_bandeau_poste(S, p["titre"]))
                bandeau_pose = True
            for f in tete:
                poser(f)
            if h_tete > HPAGE:                # tableau plus long qu'une page : la suite repart d'une page neuve
                etat["y"] = HPAGE
            src = Paragraph(esc(r["source"]), S["src"]) if r.get("source") else None
            leg = Paragraph(riche(r["legende"]), S["leg"]) if r.get("legende") else None
            if not riche_:
                if src:
                    poser(Spacer(1, 4), 4)
                    poser(src)
                premiere = False
                continue
            # --- caractéristiques et schémas : à la suite si tout tient, sinon page suivante avec un titre de suite
            tc = _table_carac(S, carac, r.get("carac_titre")) if carac else None
            h_c = (_haut(tc) + 8) if tc else 0
            h_bas = (5 + _haut(leg) if leg else 0) + (4 + _haut(src) if src else 0)
            h_cap = max([_haut(Paragraph(esc(f.get("titre") or ""), S["cap"]), LARG / max(1, len(figs)) - 12)
                         for f in figs] or [0]) + 6
            h_fig_min = (10 + h_cap + HMIN + 12) if figs else 0
            if h_c + h_fig_min + h_bas > reste():
                if src:                       # la source ferme la page du tableau des codes
                    poser(Spacer(1, 4), 4)
                    poser(src)
                page()
                suite = r.get("titre_suite") or ((r.get("titre") or "") + " — caractéristiques")
                poser(_sous_titre(S, num + suite.upper(), r.get("repere")))
                poser(Spacer(1, 6), 6)
                if tc:
                    poser(tc)
            elif tc:
                poser(Spacer(1, 8), 8)
                poser(tc)
            if figs:
                poser(Spacer(1, 10), 10)
                voulu = float(r.get("hauteur") or HDEF)
                dispo = reste() - h_cap - 12 - h_bas - 2
                if dispo < HMIN:              # ne peut arriver que si les caractéristiques remplissent la page
                    page()
                    dispo = reste() - h_cap - 12 - h_bas - 2
                poser(_figures(S, figs, dossier, max(HMIN, min(voulu, dispo))))
            if leg:
                poser(Spacer(1, 5), 5)
                poser(leg)
            if src:
                poser(Spacer(1, 4), 4)
                poser(src)
            premiere = False

    doc = BaseDocTemplate(pdf_path, pagesize=(W, H), leftMargin=MG, rightMargin=W - MD,
                          title=("Fiche technique — Devis " + str(data.get("devis") or "")).strip(" —"),
                          author=data.get("auteur") or "", subject=data.get("objet") or "")
    cadre = Frame(MG, H - BAS, LARG, HPAGE, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="p", frames=[cadre], onPage=_decor(data, logo))])
    doc.build(E, canvasmaker=_Canevas)
    return pdf_path


if __name__ == "__main__":
    import json
    import sys
    src = sys.argv[1]
    render(json.load(open(src, encoding="utf-8")), sys.argv[2], os.path.dirname(os.path.abspath(src)))
