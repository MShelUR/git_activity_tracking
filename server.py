from json import dumps
from sqlite3 import connect
from time import time

from bcrypt import checkpw
from flask import Flask, request
from flask_cors import CORS

from github_utils import get_repos, get_repo_edits, get_favorites, get_repo_details, get_repo_commits, get_commit_details, get_avatar

def verify_db():
    with connect("final_project.db") as db:
        # make cursor for interacting with db
        cursor = db.cursor()

        # verify repos exists
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS repos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                owner TEXT,
                creation_time TEXT,
                stars INTEGER,
                commits INTEGER,
                license TEXT,
                readme TEXT,
                last_updated INTEGER
            )
        ''')

        # verify user profiles exist
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                picture TEXT,
                last_updated INTEGER
            )
        ''')


        db.commit()
        


# SQL utils

def save_profile_picture(name, picture):
    with connect("final_project.db") as db:
        cursor = db.cursor()

        # upsert (replace existing cache)
        cursor.execute('''
            INSERT INTO user_profiles (name, picture, last_updated)
            VALUES (?, ?, ?)
        ''', (name, picture, int(time())))

        db.commit()

def get_profile_picture(name):
    with connect("final_project.db") as db:
        cursor = db.cursor()
        cursor.execute(
            "SELECT * FROM user_profiles WHERE name = ?",
            (name,)
        )
        result = cursor.fetchone()

        if result:
            # if there is a saved profile picture, return the picture
            return result[2]



def get_cached_repo(repo):
    owner, name = repo.split("/", 1)

    cached_result = None

    with connect("final_project.db") as db:
        cursor = db.cursor()
        cursor.execute(
            "SELECT * FROM repos WHERE owner = ? AND name = ?",
            (owner, name)
        )
        cached_result = cursor.fetchone()

    if cached_result:
        return {
            # skip 0, that's internal uid
            "name": cached_result[1],
            "owner": cached_result[2],
            "creation_time": cached_result[3],
            "stars": cached_result[4],
            "commits": cached_result[5],
            "license": cached_result[6],
            "readme": cached_result[7]
        }
    return []

def store_repo_cache(name, owner, creation_time, stars, commits, license, readme):
    with connect("final_project.db") as db:
        cursor = db.cursor()

        # upsert (replace existing cache)
        cursor.execute('''
            INSERT INTO repos (name, owner, creation_time, stars, commits, license, readme, last_updated)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (name, owner, creation_time, stars, commits, license, readme, int(time())))

        db.commit()

# not currently used, when cache expiration is added, this will be very useful!
def delete_cached_repo(repo):
    owner, name = repo.split("/", 1)

    with connect("final_project.db") as db:
        cursor = db.cursor()
        cursor.execute(
            "DELETE FROM repos WHERE name = ? AND owner = ?",
            (name, owner)
        )
        db.commit()

# not currently used, when background repo tracking is added, this will be very useful!
def update_cached_repo(name, owner, creation_time=None, stars=None, commits=None, license=None, readme=None):
    fields = []
    values = []

    if creation_time is not None:
        fields.append("creation_time = ?")
        values.append(creation_time)

    if stars is not None:
        fields.append("stars = ?")
        values.append(stars)

    if commits is not None:
        fields.append("commits = ?")
        values.append(commits)

    if license is not None:
        fields.append("license = ?")
        values.append(license)

    if readme is not None:
        fields.append("readme = ?")
        values.append(readme)

    # always update timestamp
    fields.append("last_updated = ?")
    values.append(int(time()))

    # nothing to update
    if not fields:
        return

    values.extend([name, owner])

    query = f"""
        UPDATE repos
        SET {", ".join(fields)}
        WHERE name = ? AND owner = ?
    """

    with connect("final_project.db") as db:
        cursor = db.cursor()
        cursor.execute(query, values)
        db.commit()


def run_server():

    # make sure db exists
    verify_db()


    # run the server
    app = Flask(__name__)
    CORS(app)

    # return repos under a user
    @app.route('/github_user')
    def get_user_repos():
        username = request.args.get('name', '')

        if username == '':
            return []
        
        user_repos = get_repos(username)

        return user_repos
    
    # return repos a user favorited
    @app.route('/user_favorites')
    def get_user_favorites():
        username = request.args.get('name', '')

        if username == '':
            return []
        
        user_favorites = get_favorites(username)

        return user_favorites

    # return the csv of commit edits by day and file type
    @app.route('/edits_csv')
    def edits_csv():
        repo_name = request.args.get('repo', '')
        languages = request.args.getlist('lang')

        if repo_name == '':
            return []
        
        repo_edits = get_repo_edits(repo_name, languages)

        if repo_edits:
            return repo_edits
        
        return []
     
    # get details about a specific repository
    @app.route('/repo_details')
    def repo_details():
        repo = request.args.get('repo', '')

        if repo == '':
            return []
        
        # check if details are already cached

        cached_details = get_cached_repo(repo)

        if cached_details:
            return cached_details
        
        # if details aren't cached, get them from the api and save them

        details = get_repo_details(repo)

        store_repo_cache(
            details['name'],
            details['owner'],
            details['creation_date'],
            details['stars'],
            details['total_commits'],
            details['license'],
            details['readme']
        )

        return details
    
    # get list of commits from a specific repository
    @app.route('/commits')
    def commits():
        repo = request.args.get('repo', '')
        languages = request.args.getlist('lang')
        start = request.args.get('start', '')
        end = request.args.get('end', '')

        if repo == '':
            return []
        
        data = get_repo_commits(repo, languages, start, end)

        
        return data
    
    # get more information about a specific commit
    @app.route('/commit_details')
    def commit_details():
        repo = request.args.get('repo', '')
        commit_hash = request.args.get('commit', '')

        if repo == '' or commit_hash == '':
            return []


        result = get_commit_details(repo, commit_hash)

        user = result["author"]
        email = "some_email@domain.com"

        profile_picture = get_profile_picture(user)

        if not profile_picture:
            profile_picture = get_avatar(user, email)
            if profile_picture:
                save_profile_picture(user, profile_picture)

        result["avatar_base64"] = profile_picture

        try:

            return result
        except:
            return []



    app.run(debug=True, port=5000)

if __name__ == '__main__':
    # runs the app on http://127.0.0.1 by default
    #       this maps to 10.0.2.2 inside of Android Studio
    #       127.0.0.1:5000 on my personal server maps to https://chambers-mineral-worldcat-usage.trycloudflare.com,
    #           so this can be accessed by an android app on wifi!

    run_server()