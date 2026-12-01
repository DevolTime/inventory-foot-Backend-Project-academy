# Backend — Sistema de gestión para restaurante

API privada construida con **FastAPI** y **MongoDB**. Gestiona ingredientes, proveedores, compras, lotes con FEFO, mermas, recetas, ventas, usuarios y reportes básicos.

## Requisitos

- Python 3.11 o superior.
- MongoDB configurado como **replica set** de un nodo (las transacciones lo requieren).
- Entorno virtual `venv`.

## Instalación

### Windows (PowerShell)

Desde la raíz del proyecto:

```powershell
python -m venv venv
& .\venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### Linux / bash

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Completa `MONGO_URI` y `DATABASE_NAME` en `.env`. `ALLOWED_ORIGINS` es opcional; si no se define, se permiten los orígenes locales de Angular en los puertos 4200.

El archivo `.env` está ignorado por Git. **No subir secretos al repositorio.**

## MongoDB

Las operaciones críticas usan transacciones, por lo que MongoDB debe iniciarse como **replica set**. Si arrancas `mongod` sin `--replSet`, el login y las consultas funcionan, pero crear ingredientes, compras, mermas o ventas falla. La API responde entonces con un mensaje que indica cómo corregirlo.

### Windows (PowerShell)

```powershell
mongod --replSet rs0 --dbpath <ruta-local-de-datos>
mongosh --eval "rs.initiate()"
```

### Linux / bash

Opción manual, en una terminal aparte:

```bash
mkdir -p ~/mongodb-data

mongod --replSet rs0 --dbpath ~/mongodb-data --bind_ip 127.0.0.1 --port 27017
```

En otra terminal, solo la primera vez:

```bash
mongosh --eval "rs.initiate()"
mongosh --eval "rs.status().ok"
```

El segundo comando debe devolver `1`.

Si MongoDB corre como servicio, agrega esto al final de `/etc/mongod.conf`:

```yaml
replication:
  replSetName: rs0
```

Luego reinicia e inicia el replica set:

```bash
sudo systemctl restart mongod
mongosh --eval "rs.initiate()"
```

No es necesaria autenticación para el entorno local actual.

## Crear el primer administrador

En Windows:

```powershell
& .\venv\Scripts\python.exe scripts\create_admin.py
```

En Linux:

```bash
source venv/bin/activate
python scripts/create_admin.py
```

El script pide usuario, email opcional y contraseña por consola. La contraseña nunca se guarda en texto plano.

## Arrancar la API

En Windows:

```powershell
& .\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

En Linux:

```bash
source venv/bin/activate
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

También puedes usar el script, que valida el entorno y el `.env`:

```bash
./scripts/start-backend.sh
```

- Documentación interactiva: `http://127.0.0.1:8000/docs`
- Esquema OpenAPI: `http://127.0.0.1:8000/openapi.json`
- Health check: `http://127.0.0.1:8000/api/health`

## Scripts de arranque en Linux

Con MongoDB y la API en terminales separadas:

```bash
# Terminal 1
./scripts/start-mongo.sh

# Terminal 2 (solo la primera vez, en otra terminal)
mongosh --eval "rs.initiate()"

# Terminal 2
./scripts/start-backend.sh
```

El frontend se arranca desde su propio repositorio con `./scripts/start-frontend.sh`. Debe quedar en `http://127.0.0.1:4200`.

## Si no deja registrar inventario o mermas

1. Revisa arriba a la derecha el rol del usuario. Solo `admin` y `staff` pueden crear ingredientes, ajustar stock y registrar mermas.
2. Comprueba que MongoDB esté como replica set:

   ```bash
   mongosh --eval "rs.status().ok"
   ```

   Debe devolver `1`. Si devuelve un error, vuelve a la sección **MongoDB**.

3. Si la API responde con un mensaje sobre replica set, no es un problema del frontend: el backend necesita transacciones de MongoDB.

## Roles y permisos

| Rol | Permisos principales |
| --- | --- |
| `admin` | Acceso completo: catálogo, compras, movimientos, ventas, usuarios y reportes. |
| `staff` | Catálogo, compras, movimientos, ventas y reportes. No gestiona usuarios. |
| `cajero` | Crear ventas, consultar ventas y ver reportes. |
| `mesero` | Crear ventas y consultar recetas activas. |

`cajero` y `mesero` **no** crean compras ni editan catálogos.

## Módulos disponibles

- `POST /api/auth/register`, `/login`, `/logout`, `/me`: autenticación con token opaco de 24 horas.
- `GET/PUT/DELETE /api/ingredients/`: catálogo de ingredientes. `PUT` acepta `active` para reactivar.
- `GET/POST/PUT/DELETE /api/suppliers/`: proveedores.
- `POST/GET /api/purchases/`: compras con lotes y vencimiento por ítem.
- `POST /api/inventory-movements/` y `POST /api/waste/`: movimientos y mermas.
- `GET /api/batches/`: lotes disponibles.
- `GET/POST/PUT/DELETE /api/recipes/`: recetas con ingredientes por plato.
- `POST/GET /api/sales/`: ventas con consumo FEFO en una sola transacción.
- `GET /api/reports/sales-summary`, `/top-recipes`, `/expiring-batches`: reportes mínimos.
- `GET/PATCH /api/users/`: gestión de usuarios solo para administradores.

Los recursos se **desactivan**, nunca se borran físicamente.

## Decisiones de negocio

- Conversiones con `Decimal` a unidades base: `g`, `ml` y `unit`.
- Stock cero permitido; no se permiten cantidades negativas.
- FEFO consume primero el lote que vence antes y nunca usa lotes vencidos.
- `register_movement()` es el único escritor de stock y lotes.
- Las fechas de filtro en reportes se interpretan como días UTC; `end_date` es inclusivo.
- Cambiar la contraseña cierra las sesiones abiertas de ese usuario.
- No se implementaron recuperación por email, refresh de token, devoluciones, descuentos ni edición de ventas.

## Pruebas

Con el servidor arrancado en `127.0.0.1:8000`:

```powershell
& .\venv\Scripts\python.exe tests\run_all.py
```

También se puede ejecutar una suite puntual:

```powershell
& .\venv\Scripts\python.exe tests\test_sales.py
```

Las suites crean datos de prueba y los **desactivan** al terminar. No borran información real.

## Estado

Backend completo y verificado localmente. El frontend Angular se iniciará en una fase posterior.
