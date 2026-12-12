"""Gera um template_relatorio.docx NEUTRO (sem timbre nem dados reais) com a estrutura que o
relatorio.py espera:
  - tabela 0 cuja ÚLTIMA linha é o cabeçalho (#, E-mail, Password, Nome, Setor); cada usuário vira uma
    cópia dessa linha;
  - parágrafo "Sistemas da organização envolvidos:" seguido de um item;
  - parágrafo "Sistemas externos envolvidos:" seguido de um item.
Personalize à vontade (cabeçalho, logo, recomendações), mantendo essas três âncoras.

Uso:  python gerar_template.py            (cria template_relatorio.docx ao lado)
"""
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor

DESTINO = Path(__file__).resolve().parent / "template_relatorio.docx"


def _par(doc, texto, negrito=False, tamanho=11, cor=None, alinhar=None):
    p = doc.add_paragraph()
    r = p.add_run(texto)
    r.bold, r.font.size = negrito, Pt(tamanho)
    if cor:
        r.font.color.rgb = RGBColor.from_string(cor)
    if alinhar is not None:
        p.alignment = alinhar
    return p


def gerar(destino: Path = DESTINO) -> Path:
    doc = Document()
    _par(doc, "TLP:AMBER+STRICT", negrito=True, tamanho=10, cor="C0392B", alinhar=WD_ALIGN_PARAGRAPH.RIGHT)
    _par(doc, "EXPOSIÇÃO DE DADOS SENSÍVEIS", negrito=True, tamanho=16, alinhar=WD_ALIGN_PARAGRAPH.CENTER)
    _par(doc, "Equipe de Resposta a Incidentes (CSIRT) – Organização Exemplo", tamanho=10,
         alinhar=WD_ALIGN_PARAGRAPH.CENTER)
    _par(doc, "Foram identificadas credenciais de usuários desta unidade em vazamentos de dados. "
              "As senhas abaixo aparecem parcialmente mascaradas.")

    tabela = doc.add_table(rows=2, cols=5)
    tabela.style = "Table Grid"
    titulo = tabela.rows[0].cells[0].merge(tabela.rows[0].cells[4])
    titulo.paragraphs[0].add_run("Usuários expostos").bold = True
    titulo.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    for cel, texto in zip(tabela.rows[1].cells, ["#", "E-mail", "Password", "Nome", "Setor"]):
        p = cel.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER      # o relatorio.py troca o alinhamento por célula
        r = p.add_run(texto)
        r.bold, r.font.size = True, Pt(10)

    doc.add_paragraph()
    _par(doc, "Sistemas da organização envolvidos:", negrito=True)
    _par(doc, "—")
    doc.add_paragraph()
    _par(doc, "Sistemas externos envolvidos:", negrito=True)
    _par(doc, "—")
    doc.add_paragraph()
    _par(doc, "Recomendações", negrito=True)
    for item in ("Trocar imediatamente a senha dos usuários listados e não reutilizá-la em outros serviços.",
                 "Habilitar autenticação multifator onde houver suporte.",
                 "Orientar os usuários sobre phishing e uso de gerenciador de senhas."):
        doc.add_paragraph(item, style="List Bullet")
    _par(doc, "TLP:AMBER+STRICT", negrito=True, tamanho=10, cor="C0392B", alinhar=WD_ALIGN_PARAGRAPH.RIGHT)
    doc.save(destino)
    return destino


if __name__ == "__main__":
    print("Criado:", gerar())
