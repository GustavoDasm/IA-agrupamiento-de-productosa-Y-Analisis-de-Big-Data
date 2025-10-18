import pandas as pd
import psycopg2
from datetime import datetime

# Conexión a la base de datos
conn = psycopg2.connect(
    host="localhost",
    port="5432",
    database="veninfe_servipremios",
    user="postgres",
    password="Postgresql"
)

# Definir el rango de fechas y el nombre del producto
fecha_inicio = '2025-01-01'
fecha_fin = '2025-06-01'
nombre_producto = ''  # Puedes dejarlo como "" si quieres ejecutar la consulta general y sino pon producto para traer ese producto

# Obtener el mes y año para el nombre del archivo
fecha_dt = datetime.strptime(fecha_inicio, '%Y-%m-%d')
mes_nombre = fecha_dt.strftime('%B')
mes_nombre_es = {
    'January': 'enero', 'February': 'febrero', 'March': 'marzo',
    'April': 'abril', 'May': 'mayo', 'June': 'junio',
    'July': 'julio', 'August': 'agosto', 'September': 'septiembre',
    'October': 'octubre', 'November': 'noviembre', 'December': 'diciembre'
}[mes_nombre]

anio = fecha_dt.year
nombre_archivo = f"ventas_{mes_nombre_es}_{anio}.csv"

# Determinar qué consulta usar
if nombre_producto:
    # Si se especifica un nombre de producto, usar esta consulta
    query = f"""
    SELECT 
        f.fecha, 
        f.hora, 
        f.serie, 
        a.nombre AS producto,
        d.cantidad, 
        d.preuni, 
        c.apellidos
    FROM factura AS f 
    INNER JOIN detfactu AS d ON f.idfactura = d.idfactura
    INNER JOIN articulos AS a ON d.idproduct = a.idproduct
    INNER JOIN clientes AS c ON f.idcliente = c.idcliente
    WHERE f.fecha >= '{fecha_inicio}' 
      AND f.fecha < '{fecha_fin}' 
      AND a.nombre LIKE '{nombre_producto}%';
    """
    producto_clean = nombre_producto.lower().replace(" ", "_").replace("á", "a").replace("é", "e").replace("í", "i").replace("ó", "o").replace("ú", "u")
    nombre_archivo = f"ventas_{producto_clean}_{mes_nombre_es}_{anio}.csv"
else:
    # Consulta general sin filtro de producto
    query = f"""
    SELECT 
        f.fecha, 
        f.hora, 
        f.serie, 
        d.idfactura,
        d.cantidad, 
        d.preuni, 
        c.apellidos,
        a.nombre AS producto
    FROM factura AS f 
    INNER JOIN detfactu AS d ON f.idfactura = d.idfactura
    INNER JOIN articulos AS a ON d.idproduct = a.idproduct
    INNER JOIN clientes AS c ON f.idcliente = c.idcliente
    WHERE f.fecha >= '{fecha_inicio}' AND f.fecha < '{fecha_fin}';
    """
    nombre_archivo = f"ventas_{mes_nombre_es}_{anio}.csv"
# Ejecutar la consulta y exportar a CSV
df = pd.read_sql_query(query, conn)
df.to_csv(nombre_archivo, index=False)
conn.close()

print(f"✅ Datos exportados correctamente como '{nombre_archivo}'")
