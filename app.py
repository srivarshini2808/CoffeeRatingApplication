
from flask import Flask, render_template, request, redirect, url_for
import sqlite3
import uuid

app = Flask(__name__)

DATABASE = "coffee.db"


def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_database():
    conn = get_db_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS coffees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            votes INTEGER DEFAULT 0
        )
    """)

    # Automatically migrate the old voting table
    table_info = conn.execute(
        "PRAGMA table_info(user_votes)"
    ).fetchall()

    if table_info:
        indexes = conn.execute(
            "PRAGMA index_list(user_votes)"
        ).fetchall()

        has_unique_vote_constraint = False

        for index in indexes:
            if index["unique"]:
                columns = conn.execute(
                    f"PRAGMA index_info({index['name']})"
                ).fetchall()

                column_names = [col["name"] for col in columns]

                if column_names == ["coffee_id", "voter_id"]:
                    has_unique_vote_constraint = True

        if has_unique_vote_constraint:
            conn.execute("""
                CREATE TABLE user_votes_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    coffee_id INTEGER NOT NULL,
                    voter_id TEXT NOT NULL,
                    FOREIGN KEY(coffee_id)
                    REFERENCES coffees(id) ON DELETE CASCADE
                )
            """)

            conn.execute("""
                INSERT INTO user_votes_new (coffee_id, voter_id)
                SELECT coffee_id, voter_id
                FROM user_votes
            """)

            conn.execute("DROP TABLE user_votes")
            conn.execute(
                "ALTER TABLE user_votes_new RENAME TO user_votes"
            )

    else:
        conn.execute("""
            CREATE TABLE user_votes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                coffee_id INTEGER NOT NULL,
                voter_id TEXT NOT NULL,
                FOREIGN KEY(coffee_id)
                REFERENCES coffees(id) ON DELETE CASCADE
            )
        """)

    # Add 20 coffees if the database is empty
    count = conn.execute(
        "SELECT COUNT(*) FROM coffees"
    ).fetchone()[0]

    if count == 0:
        coffees = [
            "Espresso",
            "Cappuccino",
            "Americano",
            "Latte",
            "Mocha",
            "Flat White",
            "Macchiato",
            "Caramel Macchiato",
            "Cold Brew",
            "Nitro Cold Brew",
            "Iced Coffee",
            "Affogato",
            "Irish Coffee",
            "Turkish Coffee",
            "Vietnamese Coffee",
            "French Press",
            "Filter Coffee",
            "Ristretto",
            "Cortado",
            "Doppio"
        ]

        conn.executemany(
            "INSERT INTO coffees (name) VALUES (?)",
            [(name,) for name in coffees]
        )

    # Synchronize vote counts
    conn.execute("""
        UPDATE coffees
        SET votes = (
            SELECT COUNT(*)
            FROM user_votes
            WHERE user_votes.coffee_id = coffees.id
        )
    """)

    conn.commit()
    conn.close()


@app.route("/")
def home():
    voter_id = request.cookies.get("voter_id")

    if not voter_id:
        voter_id = str(uuid.uuid4())

    conn = get_db_connection()

    coffees = conn.execute("""
        SELECT * FROM coffees
        ORDER BY votes DESC, name ASC
    """).fetchall()

    total_votes = conn.execute(
        "SELECT COUNT(*) FROM user_votes"
    ).fetchone()[0]

    voted_ids = []

    if voter_id:
        rows = conn.execute("""
            SELECT DISTINCT coffee_id
            FROM user_votes
            WHERE voter_id = ?
        """, (voter_id,)).fetchall()

        voted_ids = [row["coffee_id"] for row in rows]

    conn.close()

    response = app.make_response(
        render_template(
            "index.html",
            coffees=coffees,
            total_votes=total_votes,
            voted_ids=voted_ids
        )
    )

    response.set_cookie(
        "voter_id",
        voter_id,
        max_age=60 * 60 * 24 * 365,
        httponly=True,
        samesite="Lax"
    )

    return response


@app.route("/vote/<int:coffee_id>", methods=["POST"])
def vote(coffee_id):
    voter_id = request.cookies.get("voter_id")
    action = request.form.get("action")

    if not voter_id:
        return redirect(url_for("home"))

    conn = get_db_connection()

    coffee = conn.execute(
        "SELECT id FROM coffees WHERE id = ?",
        (coffee_id,)
    ).fetchone()

    if coffee:

        if action == "vote":

            conn.execute("""
                INSERT INTO user_votes (coffee_id, voter_id)
                VALUES (?, ?)
            """, (coffee_id, voter_id))

        elif action == "undo":

            conn.execute("""
                DELETE FROM user_votes
                WHERE id = (
                    SELECT id
                    FROM user_votes
                    WHERE coffee_id = ?
                    AND voter_id = ?
                    ORDER BY id DESC
                    LIMIT 1
                )
            """, (coffee_id, voter_id))

        conn.execute("""
            UPDATE coffees
            SET votes = (
                SELECT COUNT(*)
                FROM user_votes
                WHERE user_votes.coffee_id = coffees.id
            )
            WHERE id = ?
        """, (coffee_id,))

    conn.commit()
    conn.close()

    return redirect(url_for("home"))


@app.route("/add-coffee", methods=["POST"])
def add_coffee():
    name = request.form.get("name", "").strip()

    if name and len(name) <= 60:

        conn = get_db_connection()

        try:
            conn.execute(
                "INSERT INTO coffees (name) VALUES (?)",
                (name,)
            )
            conn.commit()

        except sqlite3.IntegrityError:
            pass

        conn.close()

    return redirect(url_for("home"))


if __name__ == "__main__":
    create_database()
    app.run(debug=True)
