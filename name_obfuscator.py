import hashlib
import json

# Lists to generate human-readable aliases
ADJECTIVES = ["Productive", "Clever", "Swift", "Brave", "Calm", "Efficient", "Lively", "Witty", "Noble", "Studious", "Empirical", "Developmental", "Astute", "Methodical", "Cognitive", "Insightful", "Pragmatic", "Diligent", "Adept", "Agile", "Resourceful"]
NOUNS = ["Developer", "Contributor", "Programmer", "Scientist", "Coder", "Theorist", "Typist", "Person", "User", "Member", "Agent", "Specialist", "Expert", "Practitioner"]

class UsernameObfuscator:
    def __init__(self, salt=None):
        # A unique salt ensures the hashes cannot be easily reverse-engineered
        self.salt = salt or hashlib.sha256(b"my_secret_salt").hexdigest()
        self.mapping = {}

    def _get_hash_index(self, username, max_len):
        # Create a unique, consistent hash for the username
        salted_name = f"{username}{self.salt}".encode('utf-8')
        hash_val = int(hashlib.sha256(salted_name).hexdigest(), 16)
        return hash_val % max_len

    def obfuscate(self, username):
        # If the username was already obfuscated, return it
        if username in self.mapping:
            return self.mapping[username]

        # Generate a unique human-readable name
        adj_idx = self._get_hash_index(f"{username}_adj", len(ADJECTIVES))
        noun_idx = self._get_hash_index(f"{username}_noun", len(NOUNS))
        
        alias = f"{ADJECTIVES[adj_idx]}{NOUNS[noun_idx]}"
        
        # Ensure the generated alias is uniquely mapped (handle edge case of collision)
        suffix = 1
        while alias in self.mapping.values():
            alias = f"{ADJECTIVES[adj_idx]}{NOUNS[noun_idx]}{suffix}"
            suffix += 1

        self.mapping[username] = alias
        return alias