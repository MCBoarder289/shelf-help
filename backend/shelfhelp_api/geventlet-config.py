import os

try:
    import gevent.monkey

    gevent.monkey.patch_all()
except ImportError:
    pass

# Render's Docker runtime requires the app to listen on 0.0.0.0:$PORT (the native Python
# runtime's buildpack handled this for us; Docker does not).
bind = f"0.0.0.0:{os.environ.get('PORT', '10000')}"
