import requests
import urllib.parse
from flask import redirect, render_template, request, session
from functools import wraps



def apology(message, code=400):
    """Render message as an apology to user."""
    def escape(s):
        """
        Escape special characters.

        https://github.com/jacebrowning/memegen#special-characters
        """
        for old, new in [("-", "--"), (" ", "-"), ("_", "__"), ("?", "~q"),
                         ("%", "~p"), ("#", "~h"), ("/", "~s"), ("\"", "''")]:
            s = s.replace(old, new)
        return s
    return render_template("apology.html", top=code, bottom=escape(message)), code


def login_required(f):
    """
    Decorate routes to require login.

    https://flask.palletsprojects.com/en/1.1.x/patterns/viewdecorators/
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get("user_id") is None:
            return redirect("/login")
        return f(*args, **kwargs)
    return decorated_function


def lookup(symbol):
    """Look up quote for symbol."""
    
    # Hardcoding API keys
    twelve_data_api_key = "35c54aec78ad4fa5a197ceea21717120"  # Replace with your actual Twelve Data API key
    polygon_api_key = "CHikALRbyR9lpJM9O8g6x2_R2l4OKhiD"  # Replace with your actual Polygon API key
    
    if not twelve_data_api_key or not polygon_api_key:
        return None

    # Use Twelve Data API to get the latest price
    try:
        twelve_data_url = f"https://api.twelvedata.com/price?symbol={urllib.parse.quote_plus(symbol)}&apikey={twelve_data_api_key}"
        price_response = requests.get(twelve_data_url)
        price_data = price_response.json()
        if price_response.status_code != 200 or "price" not in price_data:
            return None
        latest_price = float(price_data["price"])
    except (requests.RequestException, ValueError):
        return None
    
    # Use Polygon API to get the full name
    try:
        polygon_url = f"https://api.polygon.io/v3/reference/tickers/{urllib.parse.quote_plus(symbol)}?apiKey={polygon_api_key}"
        polygon_response = requests.get(polygon_url)
        polygon_data = polygon_response.json()
        if polygon_response.status_code != 200 or "results" not in polygon_data:
            return None
        name = polygon_data["results"].get("name", "N/A")
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return None
    
    # Return the formatted data
    return {
        "name": name,
        "symbol": symbol,
        "price": latest_price
    }


def usd(value):
    """Format value as USD."""
    return f"${value:,.2f}"


