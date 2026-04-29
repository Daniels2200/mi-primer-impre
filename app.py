import os
import base64
import json
import re
from flask import Flask, request, jsonify, render_template, Response
from flask_cors import CORS
from dotenv import load_dotenv
from google import genai
from google.genai import types
from xml.etree.ElementTree import Element, SubElement, tostring
import xml.dom.minidom

# 1. CONFIGURACIÓN INICIAL
load_dotenv()
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

app = Flask(__name__)
CORS(app)

# ── Helpers de formato ──────────────────────────────────────────────────────

def formatear_ruc(valor):
    digits = re.sub(r'\D', '', str(valor or ''))
    return digits.zfill(13)[:13]

def formatear_num_venta(valor):
    digits = re.sub(r'\D', '', str(valor or ''))
    digits = digits.zfill(15)[:15]
    return f"{digits[0:3]}-{digits[3:6]}-{digits[6:15]}"

def formatear_autorizacion(valor):
    digits = re.sub(r'\D', '', str(valor or ''))
    if len(digits) <= 10:
        return digits.zfill(10)
    return digits

def tp_id_prov(ruc):
    """Determina el tipo de identificación del proveedor según RUC/cédula."""
    if len(ruc) == 13:
        return '01'   # RUC
    elif len(ruc) == 10:
        return '05'   # Cédula
    return '01'

# ── Rutas ───────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/procesar', methods=['POST'])
def procesar():
    if 'file' not in request.files:
        return jsonify({"error": "No hay archivo"}), 400

    file = request.files['file']
    if not file.filename.lower().endswith('.pdf'):
        return jsonify({"error": "Solo se aceptan archivos PDF"}), 400

    try:
        pdf_bytes = file.read()

        prompt = """
Eres un asistente contable especializado en documentos tributarios de Ecuador para el SRI.
Este PDF puede tener VARIAS PÁGINAS. Cada página contiene UN documento tributario distinto
(factura o nota de venta). Debes generar UN objeto por cada página en el array "facturas".

══════════════════════════════════════════════════════
EXTRACCIÓN DE CAMPOS — LEE CON MÁXIMA PRECISIÓN
══════════════════════════════════════════════════════

1. ruc_id  →  RUC o cédula del PROVEEDOR (quien emite el documento).
   - Extrae EXACTAMENTE los dígitos que aparecen en el documento.
   - Formato final: 13 dígitos numéricos, sin guiones ni espacios.
   - Ejemplo correcto: "0602437055001"

2. num_venta  →  Número del comprobante (establecimiento-punto emisión-secuencial).
   - Extrae los tres grupos de dígitos que aparecen en el documento.
   - Formato final OBLIGATORIO: "000-000-000000000"
     · Grupo 1: 3 dígitos (establecimiento)
     · Grupo 2: 3 dígitos (punto de emisión)
     · Grupo 3: 9 dígitos (secuencial)
   - Ejemplo correcto: "001-001-000001404"

3. autorizacion  →  Número de autorización del SRI que aparece en el documento.
   - Puede ser un número de 10 dígitos o una clave de acceso de 37/49 dígitos.
   - Extrae EXACTAMENTE los dígitos, sin espacios ni guiones.
   - Ejemplo 10 dígitos: "1132968341"
   - Ejemplo clave acceso: "1403202601069170996500110010010000014041132968341"

4. fecha_er  →  Fecha de emisión del documento.
   - Formato: "DD/MM/YYYY"
   - Ejemplo: "14/03/2026"

══════════════════════════════════════════════════════
TIPO DE COMPROBANTE
══════════════════════════════════════════════════════
- tipo_comp: '01' si es FACTURA, '02' si es NOTA DE VENTA.
- sustento: siempre '02'.

══════════════════════════════════════════════════════
REGLAS DE MONTOS
══════════════════════════════════════════════════════
- NOTA DE VENTA (tipo 02): total → base_no_objeto. El resto en 0.00.
- FACTURA con IVA (tipo 01): subtotal sin IVA → base_dif_0, IVA → monto_iva.
- FACTURA sin IVA (tipo 01): subtotal → base_0.

══════════════════════════════════════════════════════
RETENCIONES EN LA FUENTE (array)
══════════════════════════════════════════════════════
Extrae TODAS las retenciones. Códigos SRI:
  332 = Régimen RIMPE — Nota de Venta (0%)
  312 = Transferencia bienes muebles (1%)
  302 = Servicios mano de obra (2%)
  303 = Servicios entre sociedades (8%)
  301 = Honorarios profesionales (10%)
  307 = Arrendamiento bienes inmuebles (8%)
  310 = Rendimientos financieros (2%)
  304 = Publicidad y comunicación (1%)
  340 = Servicios de construcción (1%)
  341 = Bienes agropecuarios (1%)
  322 = Otras retenciones 1%
  323 = Otras retenciones 2%
  325 = Otras retenciones 8%

REGLA NOTA DE VENTA: agrega siempre cod_retencion=332,
concepto="RÉGIMEN RIMPE", porc_retencion=0,
base_imp_ret=total de la nota, valor_retenido=0.00.

══════════════════════════════════════════════════════
FORMATO DE RESPUESTA
══════════════════════════════════════════════════════
Devuelve SOLO JSON puro, sin bloques de código, sin texto adicional:
{
  "facturas": [
    {
      "sustento": "02",
      "fecha_er": "DD/MM/YYYY",
      "ruc_id": "0000000000000",
      "tipo_comp": "01",
      "num_venta": "000-000-000000000",
      "autorizacion": "0000000000",
      "base_0": 0.00,
      "base_dif_0": 0.00,
      "base_no_objeto": 0.00,
      "monto_iva": 0.00,
      "retenciones": [
        {
          "cod_retencion": "332",
          "concepto": "RÉGIMEN RIMPE",
          "base_imp_ret": 0.00,
          "porc_retencion": 0.00,
          "valor_retenido": 0.00
        }
      ]
    }
  ]
}
"""

        response = client.models.generate_content(
            model='gemini-2.5-flash-lite',
            contents=[
                types.Part.from_bytes(data=pdf_bytes, mime_type='application/pdf'),
                types.Part.from_text(text=prompt)
            ]
        )

        res_text = response.text.strip()

        match = re.search(r'\{.*\}', res_text, re.DOTALL)
        if match:
            res_text = match.group(0)

        parsed = json.loads(res_text)

        for f in parsed.get('facturas', []):
            f['ruc_id']       = formatear_ruc(f.get('ruc_id', ''))
            f['num_venta']    = formatear_num_venta(f.get('num_venta', ''))
            f['autorizacion'] = formatear_autorizacion(f.get('autorizacion', ''))

        res_text = json.dumps(parsed, ensure_ascii=False)

        total = len(parsed.get('facturas', []))
        print(f"Total documentos procesados: {total}")
        return res_text, 200, {'Content-Type': 'application/json'}

    except json.JSONDecodeError:
        print(f"Gemini no devolvió JSON válido: {res_text}")
        return jsonify({"error": "La IA no devolvió un formato válido. Intenta de nuevo."}), 500
    except Exception as e:
        print(f"Error: {str(e)}")
        return jsonify({"error": str(e)}), 500


# ── NUEVO ENDPOINT: Generar XML formato SRI DIM ──────────────────────────────

@app.route('/generar_xml', methods=['POST'])
def generar_xml():
    try:
        payload = request.get_json(force=True)

        cabecera   = payload.get('cabecera', {})
        facturas   = payload.get('facturas', [])

        ruc        = cabecera.get('ruc', '0000000000000')
        razon      = cabecera.get('razon_social', '')
        periodo    = cabecera.get('periodo', '01/2026')   # MM/YYYY

        # Separar mes y año del periodo
        partes = periodo.split('/')
        mes  = partes[0].zfill(2) if len(partes) >= 2 else '01'
        anio = partes[1] if len(partes) >= 2 else '2026'

        # ── Construcción del XML ────────────────────────────────────────────
        iva_el = Element('iva')

        def txt(parent, tag, value):
            el = SubElement(parent, tag)
            el.text = str(value)
            return el

        txt(iva_el, 'TipoIDInformante', 'R')
        txt(iva_el, 'IdInformante', ruc)
        txt(iva_el, 'razonSocial', razon)
        txt(iva_el, 'Anio', anio)
        txt(iva_el, 'Mes', mes)
        txt(iva_el, 'totalVentas', '0.00')
        txt(iva_el, 'codigoOperativo', 'IVA')

        compras_el = SubElement(iva_el, 'compras')

        for f in facturas:
            # ── Descomponer num_venta → 3+3+9 dígitos ──────────────────────────
            # FIX: secuencial SIEMPRE con 9 dígitos (ceros a la izquierda)
            # Ej: 001-001-000001404  →  secuencial = '000001404'
            num_venta = f.get('num_venta', '001-001-000000001')
            solo_dig  = re.sub(r'\D', '', num_venta).zfill(15)[:15]
            establecimiento = solo_dig[0:3]          # ej: '001'
            punto_emision   = solo_dig[3:6]          # ej: '001'
            secuencial      = solo_dig[6:15]         # ej: '000001404' — 9 dígitos con ceros

            ruc_prov     = f.get('ruc_id', '')
            fecha        = f.get('fecha_er', '01/01/2026')
            autorizacion = f.get('autorizacion', '0000000000')
            tipo_comp    = f.get('tipo_comp', '01')
            sustento     = f.get('sustento', '02')

            # ── Mapeo de bases por tipo de comprobante ─────────────────────────
            # FIX: NOTA DE VENTA (02) → el total va en baseNoGraIva Y baseImpExe
            #      FACTURA con IVA    → base_dif_0 → baseImpGrav, iva → montoIva
            #      FACTURA sin IVA    → base_0 → baseNoGraIva

            v_base_0   = float(f.get('base_0',        0))
            v_base_dif = float(f.get('base_dif_0',    0))
            v_base_no  = float(f.get('base_no_objeto', 0))
            v_iva      = float(f.get('monto_iva',      0))

            if tipo_comp == '02':
                # NOTA DE VENTA: valor total SOLO en baseNoGraIva (No objeto de IVA)
                # baseImpExe (Exenta) = 0.00
                xml_baseNoGraIva = f'{v_base_no:.2f}'
                xml_baseImpGrav  = '0.00'
                xml_baseImpExe   = '0.00'
                xml_montoIva     = '0.00'
            else:
                # FACTURA
                xml_baseNoGraIva = f'{v_base_0:.2f}'
                xml_baseImpGrav  = f'{v_base_dif:.2f}'
                xml_baseImpExe   = '0.00'
                xml_montoIva     = f'{v_iva:.2f}'

            dc = SubElement(compras_el, 'detalleCompras')
            txt(dc, 'codSustento',      sustento)
            txt(dc, 'tpIdProv',         tp_id_prov(ruc_prov))
            txt(dc, 'idProv',           ruc_prov)
            txt(dc, 'tipoComprobante',  tipo_comp)
            txt(dc, 'parteRel',         'NO')
            txt(dc, 'fechaRegistro',    fecha)
            txt(dc, 'establecimiento',  establecimiento)
            txt(dc, 'puntoEmision',     punto_emision)
            txt(dc, 'secuencial',       secuencial)
            txt(dc, 'fechaEmision',     fecha)
            txt(dc, 'autorizacion',     autorizacion)
            txt(dc, 'baseNoGraIva',     xml_baseNoGraIva)
            txt(dc, 'baseImponible',    '0.00')
            txt(dc, 'baseImpGrav',      xml_baseImpGrav)
            txt(dc, 'baseImpExe',       xml_baseImpExe)
            txt(dc, 'montoIce',         '0.00')
            txt(dc, 'montoIva',         xml_montoIva)
            txt(dc, 'valRetBien10',     '0.00')
            txt(dc, 'valRetServ20',     '0.00')
            txt(dc, 'valorRetBienes',   '0.00')
            txt(dc, 'valRetServ50',     '0.00')
            txt(dc, 'valorRetServicios','0.00')
            txt(dc, 'valRetServ100',    '0.00')
            txt(dc, 'valorRetencionNc', '0.00')
            txt(dc, 'totbasesImpReemb', '0.00')

            # pagoExterior
            pe = SubElement(dc, 'pagoExterior')
            txt(pe, 'pagoLocExt',          '01')
            txt(pe, 'paisEfecPago',         'NA')
            txt(pe, 'aplicConvDobTrib',     'NA')
            txt(pe, 'pagExtSujRetNorLeg',   'NA')

            # Retenciones AIR
            retenciones = f.get('retenciones', [])
            if retenciones:
                air_el = SubElement(dc, 'air')
                for r in retenciones:
                    if not r.get('cod_retencion'):
                        continue
                    da = SubElement(air_el, 'detalleAir')
                    txt(da, 'codRetAir',      r.get('cod_retencion', ''))
                    txt(da, 'baseImpAir',     f'{float(r.get("base_imp_ret",   0)):.2f}')
                    txt(da, 'porcentajeAir',  f'{float(r.get("porc_retencion", 0)):.2f}')
                    txt(da, 'valRetAir',      f'{float(r.get("valor_retenido", 0)):.2f}')

        # ── Serializar sin pretty-print (SRI no exige indentación) ──────────
        xml_str = '<?xml version="1.0" encoding="UTF-8" standalone="no"?>' + \
                  tostring(iva_el, encoding='unicode')

        # Nombre de archivo: AT-MMYYYY.xml
        filename = f'AT-{mes}{anio}.xml'

        return Response(
            xml_str,
            mimetype='application/xml',
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"',
                'Access-Control-Expose-Headers': 'Content-Disposition'
            }
        )

    except Exception as e:
        print(f"Error generando XML: {str(e)}")
        return jsonify({"error": str(e)}), 500


# 3. ENCENDIDO
if __name__ == '__main__':
    print("Servidor encendido en http://127.0.0.1:5000")
    app.run(debug=True, port=5000)
