import sqlite3
from contextlib import closing

from relinos.config import dbPath
from relinos.scraping_api import moveExtraction, searchRoutines, getRoutine, addRoutine, moveRoutine


def normalizeRoutineBodies():
    """ removes name from routine body ( only record is kept in database """
    for r in searchRoutines("", limit=999_999_999):
        fullRoutine, success = getRoutine(r["name"])
        if not success:
            raise Exception("Unknown error report an issue to https://github.com/realsirjoe/relinos/issues")

        fullRoutine.version = "0.8" # update version

        # new addRoutine strips name from body ( 000.json file )
        addRoutine(fullRoutine, overwrite=True)

if __name__ == "__main__":
    print("relinos 0.8.0 Migration:\nChanging routine and extraction names to be unique among each other\n")

    with closing(sqlite3.connect(dbPath)) as conn, conn:
        rows = conn.execute("SELECT DISTINCT t1.name FROM extractions t1 INNER JOIN routines t2 ON LOWER(TRIM(t1.name)) = LOWER(TRIM(t2.name));").fetchall()

    for row in rows:
        name = row[0]
        print(f"Using name '{name}' as both routine and extraction")
        while True:
            selection = input(f"Which would you like to change, routine (r) or extraction (e):").lower()

            if selection in ["r", "routine"]:
                newName = input(f"Changing routine name '{name}' to:").strip()
                if newName == "": print("Name cannot be empty"); continue
                if newName == name: print("New name must be different"); continue

                moveRoutine(name, newName)
                print(f"Changed to '{newName}'")

                break
            elif selection in ["e", "extraction"]:
                newName = input(f"Changing extraction name '{name}' to:").strip()
                if newName == "": print("Name cannot be empty"); continue
                if newName == name: print("New name must be different"); continue

                moveExtraction(name, newName)
                print(f"Changed to '{newName}'")

                break
        print("\n")

    normalizeRoutineBodies()
    print("Successfully migrated to 0.8.0")
