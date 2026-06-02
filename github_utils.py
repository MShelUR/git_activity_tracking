from subprocess import run
from json import dumps, loads
from pathlib import Path
import re
import heapq
from datetime import datetime
import base64
import hashlib
import csv as csv_lib

import flask
import matplotlib.pyplot as plt
import pandas as pd
import requests

DEBUG = False

unix_minute = 60
unix_hour = unix_minute*60
unix_day = unix_hour*24


# run git commands for checkout
def git_checkout(url):
    repo_name = url.split("https://github.com/")[1].replace("/","-")
    folder_path = "raw/git_scrape/"+repo_name
    result_path = "raw/git_logs/"+repo_name+".log"
    
    # clone if repo git is missing
    if not Path(folder_path).is_dir():
        run(['git', 'clone', '--no-checkout', url, folder_path], capture_output=True, text=True)

    # scrape logs if result is missing
    if not Path(result_path).is_file():
        with open(result_path, "w", encoding="utf-8") as out_file:
            run(['git', '-C', folder_path, 'log', '--numstat', '--pretty=format:{"commit": "%H","author": "%an","email": "%ae","time": "%ct","message": "%f"}'], stdout=out_file, check=True)
    else:
        # if the file exists, still check if it's malformed
        with open(result_path, "r", encoding="utf-8") as in_file:
            if in_file.read() != "[]":
                return result_path # isn't malformed, return it
        
        # is malformed, remake it
        with open(result_path, "w", encoding="utf-8") as out_file:
            run(['git', '-C', folder_path, 'log', '--numstat', '--pretty=format:{"commit": "%H","author": "%an","email": "%ae","time": "%ct","message": "%f"}'], stdout=out_file, check=True)
        
        return result_path

    return result_path

# run git checkout, then parse it into results folder
def checkout(url):
    #print(url)
    repo_name = url.split("https://github.com/")[1].replace("/","-").lower()
    result_path = "raw/results/"+repo_name+".json"

    # make sure git files exist
    log_path = git_checkout(url)

    if not Path(result_path).is_file():
        with open(result_path, "w", encoding="utf-8") as out_file:
            with open(log_path, "r", encoding="utf-8") as in_file:
                commits = []

                current_line_commit = None
                for line in in_file:
                    line = line.replace("\n","") # remove ending line break if it exists

                    # check if end of current commit
                    if line == "":
                        commits.append(current_line_commit)
                        current_line_commit = None
                        continue

                    # if start of new commit, read json
                    if line[0] == "{" and current_line_commit == None:
                        current_line_commit = None
                        # see if it can be read in normally
                        try:
                            current_line_commit = loads(line)
                        except:
                            # otherwise parse with regex
                            try: # try to extract fields
                                fields = re.findall(r'^{"commit": "(.*)","author": "(.*)","email": "(.*)","time": "(.*)","message": "(.*)"}$', line)[0]
                                commit_id, name, email, unix_time, commit_msg = fields
                                current_line_commit = {
                                    "commit": commit_id,
                                    "author": name,
                                    "email": email,
                                    "time": unix_time,
                                    "message": commit_msg
                                    }
                            except: # if that fails, malformed commit
                                print("malformed line:\n\t"+line)
                        current_line_commit["files_changed"] = []
                        continue

                    # otherwise, check if it's a file change
                    #   if it is, tab splitting it will yield a 3 item list
                    line_split = line.split("\t")
                    if len(line_split) == 3:
                        adds, dels, file_name = line_split
                        # try to evaluate numbers, fails when files are removed or added but unchanged internally
                        try:
                            adds = int(adds)
                            dels = int(dels)

                            current_line_commit["files_changed"].append([adds, dels, file_name])
                        except:
                            pass
                
                # check if a commit still needs to be appended
                if current_line_commit:
                    commits.append(current_line_commit)

                out_file.write(dumps(commits))

    return result_path, repo_name

def get_total_commits(repo):
    repo_name = repo.replace("/","-")
    folder_path = "raw/git_scrape/"+repo_name
    result = run(['git', '-C', folder_path, 'rev-list', '--count', '--all'], capture_output=True, text=True)

    try:
        return result.stdout.replace("\n","")
    except:
        return 0

def get_repo_details(repo):
    repo_owner, repo_name = repo.split("/", 1)

    url = f"https://api.github.com/repos/{repo_owner}/{repo_name}"
    response = requests.get(url)

    data = response.json()


    try:
        creation_date = data.get("created_at")
        stars = data.get("stargazers_count")
        license_info = None

        if data.get("license"):
            license_info = data["license"].get("name")

        readme_url = f"https://api.github.com/repos/{repo_owner}/{repo_name}/readme"
        readme_resp = requests.get(readme_url, headers={"Accept": "application/vnd.github.v3.raw"})

        readme = readme_resp.text if readme_resp.status_code == 200 else None
        total_commits = get_total_commits(repo)

        return {
            "name": repo_name,
            "owner": repo_owner,
            "creation_date": creation_date,
            "license": license_info,
            "stars": stars,
            "total_commits": total_commits,
            "readme": readme
        }
    except:
        return None

def get_rolling_commits(commits):

    commit_stats = {}
    language_counts = {}
    for commit in commits:
        # find the file types that commit contains, ignore multiplicity
        commit_languages = {}
        for line_add, line_del, file_name in commit["files_changed"]:
            file_type = file_name.split(".")[-1]
            commit_languages[file_type] = 1

        # group commits by day
        try:
            day = int(commit["time"])//unix_day*unix_day
            if not commit_stats.get(day):
                commit_stats[day] = {"total": 0, "by_language": {}, "all_commits": []}
            for l in commit_languages:
                if not commit_stats[day]["by_language"].get(l):
                    commit_stats[day]["by_language"][l] = 0
                commit_stats[day]["by_language"][l] += 1
            commit_stats[day]["total"] += 1
            commit_stats[day]["all_commits"].append(commit_languages)
        except:
            print("failed to read time column on \n\t"+commit)


        # add those file types to the rolling count
        for file_type in commit_languages:
            if not language_counts.get(file_type):
                language_counts[file_type] = 0
            language_counts[file_type] += 1
    
    #language_counts = dict(sorted(language_counts.items(), key=operator.itemgetter(1)))
    most_common_languages = heapq.nlargest(10, language_counts, key=language_counts.get)
    language_pairs = [(l, language_counts[l]) for l in most_common_languages]

    # go through filtered commits and sort out untracked languages
    filtered_stats = {}
    for day in commit_stats:
        day_stats = commit_stats[day]
        day_filtered = {"total": 0, "by_language": {}}

        for l in most_common_languages:
            l_stats = day_stats["by_language"].get(l)
            if l_stats:
                day_filtered["by_language"][l] = l_stats

        for day_commit in day_stats["all_commits"]:
            for l in most_common_languages:
                if day_commit.get(l):
                    day_filtered["total"] += 1
                    break
        
        if day_filtered["total"] != 0:
            filtered_stats[day] = day_filtered
                


    return filtered_stats, language_pairs

# W for week, ME for month
def data_to_df(data, resample="ME"):
    rows = []

    for ts, value in data.items():
        row = {
            'date': datetime.fromtimestamp(ts),
            'total': value['total']
        }
        
        for lang, count in value['by_language'].items():
            row[lang] = count
        
        rows.append(row)

    df = pd.DataFrame(rows)
    df = df.sort_values('date')
    df = df.fillna(0)  # fill missing languages with 0

    # aggregate by week / month
    # print(df)

    df = df.set_index('date')
    df = df.resample('ME').sum()

    return df

def save_df_to_csv(df, filename):
    result_folder = "processed/csv/"
    df.to_csv(result_folder+filename)

def visualize_stats(df):
    plt.figure(figsize=(10, 6))

    # Plot total
    plt.plot(df.index, df['total'], label='total', linewidth=2)

    # Plot each language
    for col in df.columns:
        if col not in ['date', 'total']:
            plt.plot(df.index, df[col], label=col)

    plt.xlabel('Date')
    plt.ylabel('Commits')
    plt.title('Commits Over Time')
    plt.legend()
    plt.grid(True)

    plt.tight_layout()
    plt.show()

def process_stats(commit_log_path):
    commits = []
    with open(commit_log_path, "r") as in_file:
        commits = loads(in_file.read())

    rolling, file_types = get_rolling_commits(commits)

    return rolling, file_types

def get_repos(user):
    results = []

    if DEBUG:
        return ["beachhead", "DiningDollarBalanceSheet", "Fast-CATS", "fast_cats", "GD_S24_Platformer", "MShelUR.github.io", "Perplexed-BabyLlama", "PyAnvilEditor", "Skytils-mining-pathfinder", "tiny_llama_npc", "traffic_enforcement_simulation", "urdocs", "Zebrafish-Tracking"]
    
    response = requests.get(f"https://api.github.com/users/{user}/repos")
    if response.status_code == 200:
        try:
            json_body = loads(response.text)
            for repo in json_body:
                results.append(repo["name"])
        except:
            print(f"error getting repos from user: {user}")
    
    return results

def get_favorites(user):
    # Endpoint for a user's starred repositories
    url = f"https://api.github.com/users/{user}/starred"
    # specify media type
    headers = {"Accept": "application/vnd.github.v3+json"}

    repos = []
    
    response = requests.get(url, headers=headers)
    
    if response.status_code == 200:
        repo_info = response.json()
        for repo in repo_info:
            repos.append(repo['full_name'])
    else:
            print(f"error getting favorites from user: {user}")
    
    return repos

def create_edits_csv(repo):

    repo_owner, repo_name = repo.split("/", 1)

    print(repo_owner, repo_name)    

    url = f"https://github.com/{repo_owner}/{repo_name}"

    commit_log_path, repo_name = checkout(url)
    stats, file_types = process_stats(commit_log_path)

    df = data_to_df(stats)
    save_df_to_csv(df, repo_name+".csv")

    return repo_name+".csv"

def get_repo_edits(repo, language_filter):
    print(repo,language_filter)
    repo_name = repo.replace("/", "-").lower()

    found_csv = None

    for csv_file in Path('processed/csv').iterdir():
        csv_name = csv_file.name.split(".csv")[0].lower()
        if csv_file.is_file() and csv_name == repo_name:
            found_csv = csv_file.name
            break

    if not found_csv:
        found_csv = create_edits_csv(repo)

    with open('processed/csv/' + found_csv, "r", newline="") as f:
        reader = list(csv_lib.reader(f))

    if not reader:
        return []

    header = reader[0]

    # If no filter, return original CSV (including header)
    if not language_filter:
        return [",".join(row) for row in reader]

    # Normalize filter
    language_filter_set = set(lang.lower() for lang in language_filter)

    # Always keep date + total
    keep_indices = []
    for i, col in enumerate(header):
        col_lower = col.lower()
        if col_lower in ("date", "total") or col_lower in language_filter_set:
            keep_indices.append(i)

    # Build filtered CSV
    output = []

    # Filter header
    filtered_header = [header[i] for i in keep_indices]
    output.append(",".join(filtered_header))

    # Filter rows
    for row in reader[1:]:
        filtered_row = [row[i] for i in keep_indices if i < len(row)]
        output.append(",".join(filtered_row))

    return output

from name_obfuscator import UsernameObfuscator
obfuscator = UsernameObfuscator()

def get_repo_commits(repo, language_filter=None, start_date=None, end_date=None, limit=50):

    repo_owner, repo_name = repo.split("/", 1)
    url = f"https://github.com/{repo_owner}/{repo_name}"

    commit_log_path, _ = checkout(url)

    with open(commit_log_path, "r") as f:
        commits = loads(f.read())

    # reverse order
    commits.sort(key=lambda c: int(c.get("time", 0)), reverse=True)

    start_dt = None
    end_dt = None

    if start_date:
        try:
            start_dt = datetime.fromisoformat(start_date)
        except:
            raise ValueError("invalid start date format, use YYYY-MM-DD")
        
    if end_date:
        try:
            end_dt = datetime.fromisoformat(end_date)
        except:
            raise ValueError("invalid start date format, use YYYY-MM-DD")

    results = []

    for commit in commits:
        if len(results) >= limit:
            break

        try:
            commit_time = datetime.fromtimestamp(int(commit["time"]))
        except:
            continue

        # filter by date
        if start_dt and commit_time < start_dt:
            continue
        if end_dt and commit_time > end_dt:
            continue

        file_counts = {}
        file_total = 0

        for file_entry in commit.get("files_changed", []):
            _, _, file_name = file_entry
            ext = file_name.split(".")[-1].lower()

            if not language_filter or ext in language_filter:
                if not file_counts.get(ext):
                    file_counts[ext] = 0
                file_counts[ext] += 1
                file_total += 1

        if file_total > 0:
            results.append({
                "author": obfuscator.obfuscate(commit.get("author")),
                "message": commit.get("message"),
                "files": list(file_counts.items()),
                "commitid": commit.get("commit")
            })

    return results


def get_avatar_from_email(email):
    email = email.strip().lower().encode("utf-8")
    email_hash = hashlib.md5(email).hexdigest()

    gravatar_url = f"https://www.gravatar.com/avatar/{email_hash}?d=identicon"

    img_response = requests.get(gravatar_url)
    if img_response.status_code != 200:
        return None

    return base64.b64encode(img_response.content).decode("utf-8")

def get_avatar(user, email):

    url = f"https://api.github.com/users/{user}"
    response = requests.get(url)
    
    if response.status_code != 200:
        return get_avatar_from_email(email)
    
    avatar_url = response.json().get('avatar_url')
    
    img_response = requests.get(avatar_url)
    
    if img_response.status_code != 200:
        return get_avatar_from_email(email)
        
    encoded_string = base64.b64encode(img_response.content).decode('utf-8')
    
    return encoded_string

def get_commit_details(repo, commit_hash):
    repo_owner, repo_name = repo.split("/", 1)
    url = f"https://github.com/{repo_owner}/{repo_name}"

    commit_log_path, _ = checkout(url)

    with open(commit_log_path, "r") as f:
        commits = loads(f.read())

    for commit in commits:
        if commit.get("commit") != commit_hash:
            continue

        files = []
        for file_entry in commit.get("files_changed", []):
            adds, dels, file_name = file_entry

            files.append({
                "name": file_name,
                "additions": adds,
                "deletions": dels
            })

        author = obfuscator.obfuscate(commit.get("author"))

        return {
            "author": author,
            "message": commit.get("message"),
            "files": files
        }

    return None

def main(url):
    commit_log_path, repo_name = checkout(url)
    stats, file_types = process_stats(commit_log_path)

    df = data_to_df(stats)
    save_df_to_csv(df, repo_name+".csv")

if __name__ == "__main__":
    #main("https://github.com/MShelUR/Zebrafish-Tracking")
    main("https://github.com/mozilla-firefox/firefox")
    #main("https://github.com/godotengine/godot")
    #main("https://github.com/godotengine/doc-status")
    get_repo_edits("godotengine/doc-status",[])

    #main('https://github.com/torvalds/linux')

    #get_favorites("MShelUR")