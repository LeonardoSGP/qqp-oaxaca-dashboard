# -*- coding: utf-8 -*-
"""
Página 7 – KPIs de la canasta básica de Oaxaca.
Muestra 10 KPIs en pestañas, cada una con título, tarjeta, gráfica, tabla,
bloques explicativos y botón de descarga CSV.
"""

import streamlit as st
import pandas as pd
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    LongTable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    TableStyle,
)
from src import queries, charts
from src.config import PACIC_LIMITE

# ---------------------------------------------------------------------------
# Cabecera informativa
# ---------------------------------------------------------------------------
st.title("KPIs – Canasta básica de Oaxaca (Catálogo Pacic)")
st.caption("Número de productos: 24 | Periodo: enero‑agosto 2026")

with st.expander("Unidades y presentaciones de los productos"):
    st.info(
        "Los precios son los registrados para la presentación comercial indicada; "
        "no están convertidos a precio por kilo, litro o pieza. Por ejemplo, el "
        "catálogo incluye botellas de aceite de distintos mililitros, productos "
        "a granel por kilogramo y paquetes con varias piezas. Por eso, los "
        "promedios por nombre de producto pueden combinar presentaciones diferentes."
    )
    presentaciones_df = queries.presentaciones_canasta().rename(columns={
        "producto": "Producto",
        "presentacion": "Presentación registrada",
        "marca": "Marca",
    })
    if presentaciones_df.empty:
        st.info("No hay presentaciones registradas para el periodo seleccionado.")
    else:
        st.dataframe(
            presentaciones_df,
            use_container_width=True,
            hide_index=True,
        )

st.subheader("Control de observaciones")
with st.spinner("Consultando cobertura mensual…"):
    control_df = queries.control_canasta_mensual()
if control_df.empty:
    st.info("No hay datos de cobertura para el catálogo Pacic en el periodo seleccionado.")
else:
    control_df = control_df.rename(columns={
        "mes": "Mes",
        "observaciones": "Observaciones",
        "productos": "Productos",
        "establecimientos": "Establecimientos",
    })
    st.dataframe(control_df, use_container_width=True, hide_index=True)

st.markdown("---")
st.subheader("Costo mensual de la canasta PACIC")
st.markdown(
    "El PACIC contempla 24 productos esenciales y establece un precio de referencia "
    f"de **${PACIC_LIMITE:,.0f}**. El costo mostrado se calcula sumando el precio "
    "promedio mensual de cada producto disponible."
)

with st.spinner("Calculando el costo mensual de la canasta…"):
    costo_df = queries.costo_canasta_mensual()

if costo_df.empty:
    st.info("No hay datos suficientes para calcular el costo mensual de la canasta.")
else:
    costo_df["estado_limite"] = costo_df["costo_canasta"].apply(
        lambda value: "Dentro del límite" if value <= PACIC_LIMITE else "Sobre el límite"
    )
    primero = costo_df.iloc[0]
    ultimo = costo_df.iloc[-1]
    cambio = float(ultimo["costo_canasta"] - primero["costo_canasta"])
    if abs(cambio) < 0.01:
        tendencia = "se mantuvo estable"
    elif cambio > 0:
        tendencia = "subió"
    else:
        tendencia = "bajó"

    met1, met2, met3 = st.columns(3)
    met1.metric("Costo más reciente", f"${ultimo['costo_canasta']:,.2f}")
    met2.metric("Cambio enero–agosto", f"${cambio:,.2f}")
    met3.metric("Productos cubiertos", f"{int(ultimo['productos_cubiertos'])}/24")

    st.plotly_chart(
        charts.linea_costo_canasta(
            costo_df,
            PACIC_LIMITE,
            "Costo mensual de la canasta vs. límite PACIC",
        ),
        use_container_width=True,
    )
    st.dataframe(
        costo_df.rename(columns={
            "mes": "Mes",
            "productos_cubiertos": "Productos cubiertos",
            "costo_canasta": "Costo de la canasta",
            "diferencia_limite": "Diferencia contra $910",
            "estado_limite": "Estado",
        }),
        use_container_width=True,
        hide_index=True,
    )
    if cambio > 0.01:
        lectura = f"subió ${cambio:,.2f}"
    elif cambio < -0.01:
        lectura = f"bajó ${abs(cambio):,.2f}"
    else:
        lectura = "se mantuvo estable"
    st.info(
        f"**Análisis:** entre {primero['mes']} y {ultimo['mes']}, el costo de la "
        f"canasta {lectura}. El último costo registrado está "
        f"{'por encima' if ultimo['costo_canasta'] > PACIC_LIMITE else 'dentro'} "
        f"del límite de ${PACIC_LIMITE:,.0f}."
    )

# Selector de KPI (compatible con Streamlit 1.67)
kpi = st.radio(
    "Selecciona el KPI que deseas visualizar",
    [
        "Precio promedio",
        "Precio máximo",
        "Precio mínimo / rango",
        "Variación mensual",
        "Variación acumulada",
        "Top 10 productos más caros",
        "Top 5 mayor alza",
        "Top 5 más estables",
        "Costo por cadena",
        "Diferencia entre cadenas",
    ],
)

# Función auxiliar para los bloques estáticos
def bloque_explicativo(que_mide: str, como_leer: str, lectura: str):
    st.markdown(f"**Qué mide:** {que_mide}")
    st.markdown(f"**Cómo leerlo:** {como_leer}")
    st.markdown(f"**Lectura de los datos:** {lectura}")


def exigir_datos(df: pd.DataFrame, mensaje: str) -> None:
    """Evita errores poco claros cuando MySQL no devuelve datos para un KPI."""
    if df.empty:
        st.info(mensaje)
        st.stop()


def mostrar_tabla(df: pd.DataFrame) -> None:
    st.dataframe(agregar_medida_precio(df), use_container_width=True, hide_index=True)


def agregar_medida_precio(df: pd.DataFrame) -> pd.DataFrame:
    if "producto" not in df.columns or "precio_por_medida" in df.columns:
        return df
    return df.merge(queries.unidades_precio_canasta(), on="producto", how="left")

@st.cache_data(ttl=600, show_spinner=False)
def obtener_datos_kpis() -> dict[str, pd.DataFrame]:
    """Obtiene los diez DataFrames que se exportan en ZIP y PDF."""
    df_min = queries.precio_minimo_por_producto()
    df_max = queries.precio_maximo_por_producto()
    df_rango = pd.merge(
        df_min[["producto", "precio_minimo"]],
        df_max[["producto", "precio_maximo"]],
        on="producto",
    )
    df_rango["rango"] = df_rango["precio_maximo"] - df_rango["precio_minimo"]

    datos = {
        "01 Precio promedio": queries.precio_promedio_por_producto(),
        "02 Precio máximo": df_max,
        "03 Precio mínimo y rango": df_rango,
        "04 Variación mensual": queries.variacion_mensual_promedio(),
        "05 Variación acumulada": queries.variacion_acumulada(),
        "06 Top 10 productos más caros": queries.top_productos_mas_caros(),
        "07 Top 5 mayor alza": queries.top_productos_mayor_alza(),
        "08 Top 5 más estables": queries.top_productos_mas_estables(),
        "09 Costo por cadena": queries.costo_canasta_por_cadena(),
        "10 Diferencia entre cadenas": queries.diferencia_precio_entre_cadenas(),
        "Presentaciones del catálogo": queries.presentaciones_canasta(),
    }
    return {
        nombre: agregar_medida_precio(df)
        for nombre, df in datos.items()
    }


def generar_zip_kpis() -> bytes:
    """Genera un ZIP con un CSV independiente para cada uno de los 10 KPIs."""
    datos = obtener_datos_kpis()
    contenido = BytesIO()
    with ZipFile(contenido, mode="w", compression=ZIP_DEFLATED) as archivo_zip:
        for indice, (titulo, df) in enumerate(datos.items(), start=1):
            nombre = f"{indice:02d}_{titulo.lower().replace(' ', '_')}.csv"
            archivo_zip.writestr(nombre, df.to_csv(index=False).encode("utf-8-sig"))
    return contenido.getvalue()


def generar_pdf_kpis() -> bytes:
    """Genera un PDF con los diez KPIs y el análisis mensual de la canasta."""
    datos = obtener_datos_kpis()
    costo_df = queries.costo_canasta_mensual()
    contenido = BytesIO()
    estilos = getSampleStyleSheet()
    titulo = ParagraphStyle(
        "TituloKpis",
        parent=estilos["Title"],
        alignment=TA_CENTER,
        textColor=colors.HexColor("#0F766E"),
        spaceAfter=12,
    )
    subtitulo = ParagraphStyle(
        "SubtituloKpis",
        parent=estilos["Normal"],
        alignment=TA_CENTER,
        fontSize=9,
        textColor=colors.HexColor("#475569"),
        spaceAfter=16,
    )
    encabezado = ParagraphStyle(
        "EncabezadoKpi",
        parent=estilos["Heading2"],
        textColor=colors.HexColor("#0F766E"),
        spaceBefore=8,
        spaceAfter=8,
    )
    celda = ParagraphStyle(
        "CeldaKpi",
        parent=estilos["Normal"],
        fontSize=7,
        leading=8,
    )

    documento = SimpleDocTemplate(
        contenido,
        pagesize=landscape(letter),
        rightMargin=0.4 * inch,
        leftMargin=0.4 * inch,
        topMargin=0.4 * inch,
        bottomMargin=0.4 * inch,
        title="KPIs de la canasta básica PACIC",
        author="QQP Oaxaca Dashboard",
    )
    elementos = [
        Paragraph("KPIs de la canasta básica PACIC", titulo),
        Paragraph(
            "Catálogo Pacic · Oaxaca · enero–agosto 2026 · "
            "Reporte generado desde el dashboard QQP Oaxaca",
            subtitulo,
        ),
    ]

    for indice, (nombre, df) in enumerate(datos.items(), start=1):
        elementos.append(Paragraph(
            f"{f'{indice}. ' if indice <= 10 else ''}{nombre}",
            encabezado,
        ))
        if df.empty:
            elementos.append(Paragraph("Sin datos disponibles.", celda))
            continue

        encabezados = [str(col) for col in df.columns]
        filas = [[Paragraph(col, celda) for col in encabezados]]
        for fila in df.itertuples(index=False, name=None):
            filas.append([
                Paragraph("" if pd.isna(valor) else str(valor), celda)
                for valor in fila
            ])
        tabla = LongTable(filas, repeatRows=1, splitByRow=1)
        tabla.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F766E")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
                colors.white,
                colors.HexColor("#F1F5F9"),
            ]),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        elementos.extend([tabla, Spacer(1, 10)])
        if indice < len(datos):
            elementos.append(PageBreak())

    elementos.append(PageBreak())
    elementos.append(Paragraph("Análisis mensual de la canasta PACIC", encabezado))
    elementos.append(Paragraph(
        f"Comparación del costo mensual de los 24 productos contra el límite "
        f"PACIC de ${PACIC_LIMITE:,.0f}. El costo se obtiene sumando el precio "
        "promedio mensual de cada producto.",
        celda,
    ))
    elementos.append(Spacer(1, 8))

    if costo_df.empty:
        elementos.append(Paragraph("Sin datos disponibles.", celda))
    else:
        costo_pdf = costo_df.copy()
        costo_pdf["estado"] = costo_pdf["costo_canasta"].apply(
            lambda value: "Dentro del límite" if value <= PACIC_LIMITE else "Sobre el límite"
        )
        costo_pdf = costo_pdf.rename(columns={
            "mes": "Mes",
            "productos_cubiertos": "Productos",
            "costo_canasta": "Costo canasta",
            "diferencia_limite": "Diferencia vs $910",
            "estado": "Estado",
        })
        filas_costo = [
            [Paragraph(str(col), celda) for col in costo_pdf.columns]
        ]
        for fila in costo_pdf.itertuples(index=False, name=None):
            filas_costo.append([
                Paragraph("" if pd.isna(valor) else str(valor), celda)
                for valor in fila
            ])
        tabla_costo = LongTable(filas_costo, repeatRows=1)
        tabla_costo.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#B45309")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
                colors.white,
                colors.HexColor("#FFF7ED"),
            ]),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        elementos.append(tabla_costo)
        primero = costo_df.iloc[0]
        ultimo = costo_df.iloc[-1]
        cambio = float(ultimo["costo_canasta"] - primero["costo_canasta"])
        tendencia = "subió" if cambio > 0.01 else "bajó" if cambio < -0.01 else "se mantuvo estable"
        elementos.extend([
            Spacer(1, 10),
            Paragraph(
                f"<b>Análisis:</b> entre {primero['mes']} y {ultimo['mes']}, "
                f"la canasta {tendencia} ${abs(cambio):,.2f}. "
                f"El último costo fue ${ultimo['costo_canasta']:,.2f}, "
                f"{'por encima' if ultimo['costo_canasta'] > PACIC_LIMITE else 'dentro'} "
                f"del límite de ${PACIC_LIMITE:,.0f}.",
                celda,
            ),
        ])

    documento.build(elementos)
    return contenido.getvalue()


st.download_button(
    "Descargar los 10 KPIs (ZIP)",
    data=generar_zip_kpis(),
    file_name="kpis_canasta_pacic.zip",
    mime="application/zip",
    help="Incluye un archivo CSV independiente para cada KPI.",
)
st.download_button(
    "Descargar los 10 KPIs (PDF)",
    data=generar_pdf_kpis(),
    file_name="kpis_canasta_pacic.pdf",
    mime="application/pdf",
    help="Incluye los 10 KPIs y el análisis mensual de la canasta contra $910.",
)


# -------------------------------------------------------------------------
# Cada opción muestra su contenido
# -------------------------------------------------------------------------
if kpi == "Precio promedio":
    st.header("Precio promedio por producto")
    df = agregar_medida_precio(queries.precio_promedio_por_producto())
    exigir_datos(df, "No hay datos de la canasta para el periodo seleccionado.")
    top = df.iloc[0]
    st.metric("Producto más caro (promedio)", top["producto"], f"${top['precio_promedio']:,}")
    st.caption(
        f"El precio se interpreta como: **{top['precio_por_medida']}**. "
        "Los productos con distintos tamaños se muestran como precio por presentación, sin normalizar."
    )
    fig = charts.barra_horizontal(df, "precio_promedio", "producto", "Precio promedio por producto")
    st.plotly_chart(fig, use_container_width=True)
    mostrar_tabla(df)
    bloque_explicativo(
        "Precio promedio de las observaciones del catálogo durante enero‑agosto 2026.",
        "Valores más altos indican mayor costo del bien.",
        f"El producto con mayor precio promedio es {top['producto']} con ${top['precio_promedio']:,}."
    )
    st.download_button("Descargar CSV", df.to_csv(index=False).encode("utf-8"),
                       file_name="precio_promedio.csv", mime="text/csv")

elif kpi == "Precio máximo":
    st.header("Precio máximo por producto")
    df = queries.precio_maximo_por_producto()
    exigir_datos(df, "No hay datos de precios máximos para el periodo seleccionado.")
    top = df.iloc[0]
    st.metric("Producto más caro (máximo)", top["producto"], f"${top['precio_maximo']:,}")
    fig = charts.barra_horizontal(df, "precio_maximo", "producto", "Precio máximo por producto")
    st.plotly_chart(fig, use_container_width=True)
    mostrar_tabla(df)
    bloque_explicativo(
        "Precio máximo observado entre enero‑agosto 2026.",
        "Muestra el peor caso de precio pagado.",
        f"El producto con mayor precio máximo es {top['producto']} con ${top['precio_maximo']:,}."
    )
    st.download_button("Descargar CSV", df.to_csv(index=False).encode("utf-8"),
                       file_name="precio_maximo.csv", mime="text/csv")

elif kpi == "Precio mínimo / rango":
    st.header("Precio mínimo y rango por producto")
    df_min = queries.precio_minimo_por_producto()
    df_max = queries.precio_maximo_por_producto()
    df_rango = pd.merge(df_min[["producto", "precio_minimo"]], df_max[["producto", "precio_maximo"]], on="producto")
    exigir_datos(df_rango, "No hay datos suficientes para calcular el rango de precios.")
    fig = charts.barra_rango_precio(df_rango, "Rango de precios (min‑max) por producto")
    st.plotly_chart(fig, use_container_width=True)
    df_rango["rango"] = df_rango["precio_maximo"] - df_rango["precio_minimo"]
    mostrar_tabla(df_rango)
    top = df_rango.sort_values("rango", ascending=False).iloc[0]
    st.metric("Mayor rango de precios", top["producto"], f"${top['rango']:,}")
    bloque_explicativo(
        "Diferencia entre precio máximo y mínimo por producto.",
        "Un rango amplio indica alta volatilidad.",
        f"El producto con mayor rango es {top['producto']} (${top['rango']:,})."
    )
    st.download_button("Descargar CSV", df_rango.to_csv(index=False).encode("utf-8"),
                       file_name="rango_precios.csv", mime="text/csv")

elif kpi == "Variación mensual":
    st.header("Variación mensual del precio promedio (%)")
    df = queries.variacion_mensual_promedio()
    exigir_datos(df, "No hay datos mensuales suficientes para calcular la variación.")
    fig = charts.heatmap_variacion(df, "Variación mensual % (producto × periodo)")
    st.plotly_chart(fig, use_container_width=True)
    mostrar_tabla(df)
    bloque_explicativo(
        "Variación porcentual respecto al mes anterior.",
        "Valores positivos = alza, negativos = baja.",
        "Revisa la tabla para identificar la mayor subida mensual."
    )
    st.download_button("Descargar CSV", df.to_csv(index=False).encode("utf-8"),
                       file_name="variacion_mensual.csv", mime="text/csv")

elif kpi == "Variación acumulada":
    st.header("Variación acumulada (enero ↔ agosto)")
    df = queries.variacion_acumulada()
    exigir_datos(df, "No hay datos de enero y agosto para calcular la variación acumulada.")
    fig = charts.barras_variacion_acumulada(df, "Variación acumulada % entre enero y agosto")
    st.plotly_chart(fig, use_container_width=True)
    mostrar_tabla(df)
    bloque_explicativo(
        "Cambio total en precio promedio entre el primer y último mes.",
        "Positivo = alza, negativo = disminución.",
        f"El producto con mayor alza acumulada es {df.iloc[0]['producto']} (+{df.iloc[0]['delta_pct']}%)."
    )
    st.download_button("Descargar CSV", df.to_csv(index=False).encode("utf-8"),
                       file_name="variacion_acumulada.csv", mime="text/csv")

elif kpi == "Top 10 productos más caros":
    st.header("Top 10 productos más caros (precio promedio)")
    df = queries.top_productos_mas_caros()
    exigir_datos(df, "No hay productos disponibles para construir este ranking.")
    fig = charts.barras_top_productos(df, "precio_promedio", "Top 10 productos más caros")
    st.plotly_chart(fig, use_container_width=True)
    mostrar_tabla(df)
    bloque_explicativo(
        "Los 10 productos con mayor precio promedio.",
        "Orden descendente por precio.",
        f"El producto más caro es {df.iloc[0]['producto']} con ${df.iloc[0]['precio_promedio']:,}."
    )
    st.download_button("Descargar CSV", df.to_csv(index=False).encode("utf-8"),
                       file_name="top_10_caros.csv", mime="text/csv")

elif kpi == "Top 5 mayor alza":
    st.header("Top 5 productos con mayor alza acumulada")
    df = queries.top_productos_mayor_alza()
    exigir_datos(df, "No hay datos suficientes para construir el ranking de alzas.")
    fig = charts.barras_top_productos(df, "delta_pct", "Mayor alza % acumulada")
    st.plotly_chart(fig, use_container_width=True)
    mostrar_tabla(df)
    bloque_explicativo(
        "Productos con mayor aumento porcentual entre enero y agosto.",
        "Mayor delta_pct = mayor alza.",
        f"El producto con mayor alza es {df.iloc[0]['producto']} (+{df.iloc[0]['delta_pct']}%)."
    )
    st.download_button("Descargar CSV", df.to_csv(index=False).encode("utf-8"),
                       file_name="top_5_alza.csv", mime="text/csv")

elif kpi == "Top 5 más estables":
    st.header("Top 5 productos más estables (menor variación absoluta)")
    df = queries.top_productos_mas_estables()
    exigir_datos(df, "No hay datos suficientes para construir el ranking de estabilidad.")
    fig = charts.barras_top_productos(df, "abs_delta", "Menor variación absoluta")
    st.plotly_chart(fig, use_container_width=True)
    mostrar_tabla(df)
    bloque_explicativo(
        "Productos cuya variación acumulada es más cercana a cero.",
        "Valor bajo indica estabilidad de precios.",
        f"El producto más estable es {df.iloc[0]['producto']} ({df.iloc[0]['delta_pct']}%)."
    )
    st.download_button("Descargar CSV", df.to_csv(index=False).encode("utf-8"),
                       file_name="top_5_estables.csv", mime="text/csv")

elif kpi == "Costo por cadena":
    st.header("Costo de la canasta por cadena")
    df = queries.costo_canasta_por_cadena()
    exigir_datos(df, "No hay cadenas con cobertura suficiente para calcular el costo de la canasta.")
    fig = charts.barras_costo_cadena(df, "Costo promedio de la canasta por cadena")
    st.plotly_chart(fig, use_container_width=True)
    mostrar_tabla(df)
    bloque_explicativo(
        "Suma de los precios promedio de los productos disponibles por cadena.",
        "Mayor costo = cadena más cara.",
        "La cobertura se muestra en la tabla para comparar cadenas con cantidades similares de productos."
    )
    st.download_button("Descargar CSV", df.to_csv(index=False).encode("utf-8"),
                       file_name="costo_cadena.csv", mime="text/csv")

elif kpi == "Diferencia entre cadenas":
    st.header("Diferencia de precio entre cadenas (por producto)")
    df = queries.diferencia_precio_entre_cadenas()
    exigir_datos(df, "No hay datos suficientes para comparar cadenas.")
    fig = charts.barras_diferencia_cadenas(df, "Variación % entre la cadena más cara y la más barata")
    st.plotly_chart(fig, use_container_width=True)
    mostrar_tabla(df)
    bloque_explicativo(
        "% de diferencia entre la cadena más cara y la más barata para cada producto.",
        "Valores altos indican gran disparidad de precios entre cadenas.",
        f"El producto con mayor disparidad es {df.iloc[0]['producto']} ({df.iloc[0]['variacion_pct']}%)."
    )
    st.download_button("Descargar CSV", df.to_csv(index=False).encode("utf-8"),
                       file_name="diferencia_cadenas.csv", mime="text/csv")
