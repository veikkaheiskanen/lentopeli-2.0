import mysql.connector


def fetch_large_airports(
    host="127.0.0.1",
    port=3306,
    user="root",
    password="1234",
    database="flight_game",
):
    """Fetches large airports from local MySQL database, ensuring EFTP (Tampere-Pirkkala) is included and EFPT is excluded."""
    airports = []
    try:
        connection = mysql.connector.connect(
            host=host,
            port=port,
            database=database,
            user=user,
            password=password,
            autocommit=True,
        )
        sql_query = (
            "SELECT latitude_deg, longitude_deg, ident, name, iso_country "
            "FROM airport WHERE (type IN ('large_airport', 'large_airports') "
            "OR ident IN ('EFTP', 'TMP') OR name LIKE '%Tampere%') "
            "AND ident != 'EFPT'"
        )
        cursor = connection.cursor()
        cursor.execute(sql_query)
        airports = [row for row in cursor.fetchall() if row[2] != "EFPT"]
        connection.close()
    except Exception as error:
        print("Database connection failed:", error)

    # Filter out EFPT from airport results
    airports = [airport for airport in airports if airport[2] != "EFPT"]

    # Forcefully include Tampere-Pirkkala Airport (EFTP) if not present
    tampere_exists = any(
        airport[2] == "EFTP" or "Tampere" in airport[3]
        for airport in airports
    )
    if not tampere_exists:
        tampere_airport = (
            61.4141,
            23.6044,
            "EFTP",
            "Tampere-Pirkkala Airport",
            "FI",
        )
        airports.append(tampere_airport)

    return airports
