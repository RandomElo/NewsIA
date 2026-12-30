# Sources de la veille technologique (flux RSS gratuits), toutes mélangées dans la page « Veille tech ».
SOURCES = [
    {"source": "IT-Connect", "lien": "https://www.it-connect.fr/feed/"},
    {"source": "Korben", "lien": "https://korben.info/feed"},
    {"source": "LinuxFr", "lien": "https://linuxfr.org/news.atom"},
    {"source": "Next", "lien": "https://next.ink/feed/"},
    {"source": "CERT-FR", "lien": "https://www.cert.ssi.gouv.fr/alerte/feed/"},
    {"source": "Krebs on Security", "lien": "https://krebsonsecurity.com/feed/"},
    {"source": "The Hacker News", "lien": "https://thehackernews.com/feeds/posts/default"},
    {"source": "BleepingComputer", "lien": "https://www.bleepingcomputer.com/feed/"},
    {"source": "Dark Reading", "lien": "https://www.darkreading.com/rss.xml"},
    {"source": "Hugging Face", "lien": "https://huggingface.co/blog/feed.xml"},
    {"source": "Google DeepMind", "lien": "https://deepmind.google/blog/rss.xml"},
    {"source": "OpenAI", "lien": "https://openai.com/news/rss.xml"},
    {"source": "Simon Willison", "lien": "https://simonwillison.net/atom/everything/"},
    {"source": "MDN", "lien": "https://developer.mozilla.org/en-US/blog/rss.xml"},
    {"source": "web.dev", "lien": "https://web.dev/feed.xml"},
    {"source": "CSS-Tricks", "lien": "https://css-tricks.com/feed/"},
    {"source": "GitHub", "lien": "https://github.blog/feed/"},
    {"source": "Docker", "lien": "https://www.docker.com/blog/feed/"},
    {"source": "Kubernetes", "lien": "https://kubernetes.io/feed.xml"},
    {"source": "Cloudflare", "lien": "https://blog.cloudflare.com/rss/"},
    {"source": "Node.js", "lien": "https://nodejs.org/en/feed/blog.xml"},
    {"source": "Rust", "lien": "https://blog.rust-lang.org/feed.xml"},
    {"source": "Python", "lien": "https://blog.python.org/feeds/posts/default"},
    {"source": "PostgreSQL", "lien": "https://www.postgresql.org/news.rss"},
    {"source": "Raspberry Pi", "lien": "https://www.raspberrypi.com/news/feed/"},
    {"source": "Hackaday", "lien": "https://hackaday.com/blog/feed/"},
    {"source": "Phoronix", "lien": "https://www.phoronix.com/rss.php"},
    {"source": "LWN", "lien": "https://lwn.net/headlines/rss"},
    {"source": "The Register", "lien": "https://www.theregister.com/headlines.atom"},
    {"source": "Ars Technica", "lien": "https://feeds.arstechnica.com/arstechnica/index"},
    {"source": "Hacker News", "lien": "https://hnrss.org/frontpage?points=250"},
]

PAR_SOURCE = 3         # articles les plus récents lus par source et par passage
MAX_PAR_PASSAGE = 15   # articles résumés au maximum par passage : c'est ce qui plafonne le coût
AGE_MAX_JOURS = 7      # un article plus vieux n'est pas gardé
CONSERVATION_JOURS = 30
