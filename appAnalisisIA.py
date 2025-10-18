from fastapi import FastAPI, UploadFile, File, Request, Form
from fastapi.responses import JSONResponse, Response
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import io
from mlxtend.preprocessing import TransactionEncoder
from mlxtend.frequent_patterns import fpgrowth, association_rules
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
from sqlalchemy import create_engine
import traceback
from sqlalchemy import text 

app = FastAPI()
templates = Jinja2Templates(directory="templates")

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(request, "index.html", {})

@app.get("/productos/")
async def listar_productos():
    try:
        engine = create_engine("postgresql+psycopg2://postgres:Postgresql@localhost:5432/veninfe_servipremios")
        query = text("SELECT DISTINCT nombre FROM articulos ORDER BY nombre;")
        with engine.connect() as conn:
            result = conn.execute(query)
            productos = [row[0] for row in result.fetchall()]
        return {"productos": productos}
    except Exception as e:
        return JSONResponse(content={"error": str(e)}, status_code=500)

@app.post("/generar-datos/")
async def generar_datos(
    fecha_inicio: str = Form(...),
    fecha_fin: str = Form(...),
    nombre_producto: str = Form(""),
    accion: str = Form(...)
):
    try:
        engine = create_engine("postgresql+psycopg2://postgres:Postgresql@localhost:5432/veninfe_servipremios")
    except Exception as e:
        return JSONResponse(
            content={"error": "Error al crear engine SQLAlchemy", "detalles": str(e)},
            status_code=500
        )

    if nombre_producto:
        query = text("""
            SELECT 
                f.fecha, f.hora, f.serie, a.nombre AS producto,
                d.cantidad, d.preuni, c.apellidos, d.idfactura
            FROM factura AS f 
            INNER JOIN detfactu AS d ON f.idfactura = d.idfactura
            INNER JOIN articulos AS a ON d.idproduct = a.idproduct
            INNER JOIN clientes AS c ON f.idcliente = c.idcliente
            WHERE f.fecha >= :fecha_inicio 
              AND f.fecha < :fecha_fin 
              AND a.nombre LIKE :nombre_producto;
        """)
        params = {
            "fecha_inicio": fecha_inicio,
            "fecha_fin": fecha_fin,
            "nombre_producto": f"{nombre_producto}%"
        }
    else:
        query = text("""
            SELECT 
                f.fecha, f.hora, f.serie, d.idfactura,
                d.cantidad, d.preuni, c.apellidos, a.nombre AS producto
            FROM factura AS f 
            INNER JOIN detfactu AS d ON f.idfactura = d.idfactura
            INNER JOIN articulos AS a ON d.idproduct = a.idproduct
            INNER JOIN clientes AS c ON f.idcliente = c.idcliente
            WHERE f.fecha >= :fecha_inicio AND f.fecha < :fecha_fin;
        """)
        params = {
            "fecha_inicio": fecha_inicio,
            "fecha_fin": fecha_fin
        }

    try:
        print("Ejecutando consulta con parámetros:", params)
        df = pd.read_sql_query(query, engine, params=params)
        print("Consulta ejecutada, filas obtenidas:", len(df))
        if df.empty:
            print("No hay datos.")
            return JSONResponse(...)

        buffer = io.BytesIO()
        df.to_csv(buffer, index=False)
        buffer.seek(0)
        print("CSV creado en memoria")

        upload_file = UploadFile(filename="data.csv", file=buffer)

        if accion == "reglas":
            print("Llamando función interna reglas_asociacion")
            response = await reglas_asociacion(upload_file)
            return JSONResponse(content=response)

        elif accion == "heatmap":
            print("Llamando función interna generar_heatmap")
            response = await generar_heatmap(upload_file)
            return response

        else:
            print("Acción no válida:", accion)
            return JSONResponse(
                content={"error": "Acción no válida. Usa 'reglas' o 'heatmap'"},
                status_code=400
            )

    except Exception as e:
        traceback_str = traceback.format_exc()
        print("Error en try-except:", e)
        print(traceback_str)
        return JSONResponse(
            content={"error": "Error inesperado", "detalles": str(e), "traceback": traceback_str},
            status_code=500
        )
    
@app.post("/reglas/")
async def reglas_asociacion(file: UploadFile = File(...)):
    try:
        print("Inicio - Recibiendo archivo...")
        contenido = await file.read()
        print(f"Archivo recibido, tamaño (bytes): {len(contenido)}")

        df = pd.read_csv(io.BytesIO(contenido))
        print(f"DataFrame cargado, filas: {len(df)}, columnas: {df.columns.tolist()}")

        df['producto'] = df['producto'].astype(str).str.strip()
        df = df[df['producto'].str.len() > 0]
        df = df.dropna(subset=['producto'])
        print(f"DataFrame tras limpiar productos, filas: {len(df)}")

        if df.empty:
            print("DataFrame vacío después de limpiar productos. No hay datos para procesar.")
            return {"reglas": []}

        transacciones = df.groupby('idfactura')['producto'].apply(list).tolist()
        print(f"Número de transacciones agrupadas: {len(transacciones)}")

        te = TransactionEncoder()
        te_ary = te.fit(transacciones).transform(transacciones)
        df_encoded = pd.DataFrame(te_ary, columns=te.columns_)
        print(f"DataFrame codificado para asociación, shape: {df_encoded.shape}")

        frequent_itemsets = fpgrowth(df_encoded, min_support=0.0002, use_colnames=True)
        print(f"Frequent itemsets generados: {len(frequent_itemsets)}")

        rules = association_rules(frequent_itemsets, metric="confidence", min_threshold=0.5)
        print(f"Reglas encontradas: {len(rules)}")

        if rules.empty:
            print("No se encontraron reglas que cumplan los umbrales dados.")
            return {"reglas": []}

        rules = rules.sort_values(by=['lift', 'confidence'], ascending=False)
        rules_json = rules[['antecedents', 'consequents', 'support', 'confidence', 'lift']].to_dict(orient='records')

        for r in rules_json:
            r['antecedents'] = list(r['antecedents'])
            r['consequents'] = list(r['consequents'])

        print("Reglas procesadas y listas para enviar.")
        return {"reglas": rules_json}

    except Exception as e:
        import traceback
        print("ERROR en /reglas/:", str(e))
        traceback.print_exc()
        return {"error": str(e)}


@app.post("/generar-heatmap/")
async def generar_heatmap(file: UploadFile = File(...)):
    # Leer CSV directamente desde la subida
    contenido = await file.read()
    df = pd.read_csv(io.BytesIO(contenido))

    # Procesar columnas como en tu notebook
    df['hora'] = pd.to_datetime(df['hora'], errors='coerce').dt.hour
    df['fecha'] = pd.to_datetime(df['fecha'], format='%Y-%m-%d', errors='coerce')
    df['fecha_dt'] = df['fecha']

    dias_es = {
        "Monday": "Lunes",
        "Tuesday": "Martes",
        "Wednesday": "Miércoles",
        "Thursday": "Jueves",
        "Friday": "Viernes",
        "Saturday": "Sábado",
        "Sunday": "Domingo"
    }
    df['dia_semana'] = df['fecha'].dt.strftime("%A").map(dias_es)

    dias_ordenados = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
    df['dia_semana'] = pd.Categorical(df['dia_semana'], categories=dias_ordenados, ordered=True)

    agrupado = df.groupby(['dia_semana', 'hora'], observed=False)['cantidad'].sum().reset_index()

    pivot = agrupado.pivot_table(index='hora', columns='dia_semana', values='cantidad', aggfunc='sum', fill_value=0)

    # Nombre archivo dinámico
    fecha_sample = df['fecha_dt'].dropna().iloc[0]
    meses_es = {
        1: 'enero', 2: 'febrero', 3: 'marzo',
        4: 'abril', 5: 'mayo', 6: 'junio',
        7: 'julio', 8: 'agosto', 9: 'septiembre',
        10: 'octubre', 11: 'noviembre', 12: 'diciembre'
    }
    mes_nombre = meses_es[fecha_sample.month]
    anio = fecha_sample.year

    producto = df['producto'].iloc[0].strip().lower().replace(" ", "_") \
        .replace("á", "a").replace("é", "e").replace("í", "i").replace("ó", "o").replace("ú", "u")

    nombre_heatmap = f"heatmap_{producto}_{mes_nombre}_{anio}.png"
    titulo = f'Ventas por Día de la Semana y Hora ({producto.replace("_", " ").title()}) del mes {mes_nombre}, año {anio}.'

    # Generar heatmap
    plt.figure(figsize=(16, 8))
    sns.heatmap(pivot, cmap='YlOrRd', linewidths=0.5, linecolor='gray', annot=False, fmt=".0f")
    plt.title(titulo)
    plt.xlabel('Día de la Semana')
    plt.ylabel('Hora del Día')
    plt.yticks(rotation=0)

    # Guardar imagen en buffer
    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=300)
    plt.close()
    buf.seek(0)

    # Retornar la imagen PNG en la respuesta HTTP
    return Response(content=buf.getvalue(), media_type="image/png", headers={
        "Content-Disposition": f"attachment; filename={nombre_heatmap}"
    })
