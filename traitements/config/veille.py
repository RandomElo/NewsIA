# Sources de la veille technologique (flux RSS gratuits). Une catégorie = un élément de la page « Veille tech ».
CATEGORIES = {
    "ia": "Intelligence artificielle",
    "securite": "Cybersécurité",
    "web": "Développement web",
    "outils": "Outils et infrastructure",
}

SOURCES = [
    {"categorie": "ia", "source": "Hugging Face", "lien": "https://huggingface.co/blog/feed.xml"},
    {"categorie": "ia", "source": "Google DeepMind", "lien": "https://deepmind.google/blog/rss.xml"},
    {"categorie": "ia", "source": "OpenAI", "lien": "https://openai.com/news/rss.xml"},
    {"categorie": "securite", "source": "Krebs on Security", "lien": "https://krebsonsecurity.com/feed/"},
    {"categorie": "securite", "source": "The Hacker News", "lien": "https://thehackernews.com/feeds/posts/default"},
    {"categorie": "web", "source": "MDN", "lien": "https://developer.mozilla.org/en-US/blog/rss.xml"},
    {"categorie": "web", "source": "web.dev", "lien": "https://web.dev/feed.xml"},
    {"categorie": "web", "source": "CSS-Tricks", "lien": "https://css-tricks.com/feed/"},
    {"categorie": "outils", "source": "GitHub", "lien": "https://github.blog/feed/"},
    {"categorie": "outils", "source": "Docker", "lien": "https://www.docker.com/blog/feed/"},
    {"categorie": "outils", "source": "Node.js", "lien": "https://nodejs.org/en/feed/blog.xml"},
    {"categorie": "outils", "source": "Rust", "lien": "https://blog.rust-lang.org/feed.xml"},
    {"categorie": "outils", "source": "Hacker News", "lien": "https://hnrss.org/frontpage?points=250"},
]

PAR_SOURCE = 3        # articles les plus récents gardés par source et par passage
AGE_MAX_JOURS = 7     # un article plus vieux n'est pas gardé
CONSERVATION_JOURS = 30
