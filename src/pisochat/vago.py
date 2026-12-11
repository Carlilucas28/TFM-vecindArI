"""Cómo se traducen las expresiones vagas a filtros medibles.

Es la parte «de IA» que sustituye a la búsqueda semántica: los datos no tienen texto
libre, pero sí distancias, años y precios por m², así que frases como «cerca del metro»
o «barato para la zona» se pueden convertir en condiciones numéricas.

Los umbrales son una decisión de diseño del proyecto (hay que justificarlos en la
memoria). Los usan a la vez el extractor por reglas y el prompt de Claude, de modo que
ambos aplican exactamente los mismos criterios y la evaluación es comparable.
"""

CERCA_METRO_KM = 0.5        # «cerca del metro», «bien comunicado»
MUY_CERCA_METRO_KM = 0.25   # «al lado del metro», «junto al metro»
CENTRICO_KM = 2.0           # «céntrico», «cerca del centro»
MODERNO_ANIO = 2000         # «edificio moderno», «construcción reciente»
ANTIGUO_ANIO = 1960         # «edificio antiguo», «clásico»
PLANTA_ALTA = 3             # «planta alta», «piso alto»
GRANDE_M2 = 100             # «grande», «amplio», «espacioso»
PEQUENO_M2 = 60             # «pequeño»
# Precio relativo = precio del piso ÷ precio que estima el modelo para un piso igual
# (si el modelo no está entrenado, se usa la mediana de €/m² del barrio).
BARATO_ZONA = 1.0           # «barato para la zona», «buen precio»: por debajo de lo estimado
CHOLLO = 0.85               # «chollo», «ganga»: al menos un 15 % por debajo de lo estimado
MAS_BARATO = 0.85           # «algo más barato»: baja el precio máximo actual un 15 %
ANOMALO = 0.60              # precio < 60 % de lo estimado: anómalo (nuda propiedad, error…);
                            # se oculta por defecto salvo que el usuario pida verlos

# Conceptos que la gente pide y que el dataset no permite filtrar: se avisa, no se inventa.
NO_SOPORTADOS = ["tranquilo", "silencioso", "reformado", "vistas", "amueblado", "mascotas",
                 "luz natural por la tarde", "buenos vecinos"]

# Tabla legible: se inserta en el prompt de Claude y sirve para la memoria.
REGLAS = [
    ("cerca del metro, bien comunicado", f"dist_metro_max_km = {CERCA_METRO_KM}"),
    ("al lado / junto al / muy cerca del metro", f"dist_metro_max_km = {MUY_CERCA_METRO_KM}"),
    ("céntrico, cerca del centro", f"dist_centro_max_km = {CENTRICO_KM}"),
    ("moderno, edificio nuevo, construcción reciente", f"anio_min = {MODERNO_ANIO}"),
    ("edificio antiguo, clásico, de época", f"anio_max = {ANTIGUO_ANIO}"),
    ("obra nueva", "estados = ['obra nueva']"),
    ("para reformar, a reformar", "estados = ['a reformar']"),
    ("para entrar a vivir, en buen estado", "estados = ['buen estado', 'obra nueva']"),
    ("planta alta, piso alto", f"planta_min = {PLANTA_ALTA}"),
    ("que no sea un bajo", "planta_min = 1"),
    ("planta baja, un bajo", "planta_max = 0"),
    ("luminoso", "exterior = true (aproximación: el dato disponible es exterior/interior)"),
    ("grande, amplio, espacioso (sin cifra)", f"superficie_min = {GRANDE_M2}"),
    ("pequeño (sin cifra)", f"superficie_max = {PEQUENO_M2}"),
    ("barato para la zona, buen precio, por debajo de su valor", f"precio_rel_max = {BARATO_ZONA}"),
    ("chollo, ganga", f"precio_rel_max = {CHOLLO}"),
    ("algo más barato (sin cifra, con precio_max actual)", f"precio_max = precio_max actual × {MAS_BARATO}"),
]
