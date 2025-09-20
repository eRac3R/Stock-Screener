import os

from cs50 import SQL
from flask import Flask, flash, redirect, render_template, request, session, url_for
from flask_session import Session
from tempfile import mkdtemp
from werkzeug.security import check_password_hash, generate_password_hash
import datetime
from helpers import apology, login_required, lookup, usd
import feedparser
from transformers import pipeline
import yfinance as yf
import pandas as pd
import time

# Configure application
app = Flask(__name__)

# Ensure templates are auto-reloaded
app.config["TEMPLATES_AUTO_RELOAD"] = True

# Custom filter
app.jinja_env.filters["usd"] = usd

# Configure session to use filesystem (instead of signed cookies)
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
Session(app)

# Configure CS50 Library to use SQLite database
db = SQL("sqlite:///finance.db")

pipe = pipeline("text-classification", model="ProsusAI/finbert")

stock_symbols = [ "AAPL", "MSFT", "GOOGL", "GOOG", "AMZN", 
    "META", "TSLA", "NVDA", "ADBE", "NFLX", 
    "BRK.B", "JNJ", "JPM", "V", "PG", 
    "UNH", "XOM", "CVX", "KO", "PEP"]


def screen_stocks(min_pe, max_pe, min_eps, min_market_cap):
    filtered_stocks = []

    for symbol in stock_symbols:
        stock = yf.Ticker(symbol)
        info = stock.info

        try:
            pe_ratio = info.get("forwardPE")
            eps = info.get("trailingEps")
            market_cap = info.get("marketCap")

            if (
                pe_ratio is not None and min_pe <= pe_ratio <= max_pe and
                eps is not None and eps >= min_eps and
                market_cap is not None and market_cap >= min_market_cap
            ):
                filtered_stocks.append({
                    "Symbol": symbol,
                    "P/E Ratio": pe_ratio,
                    "EPS": eps,
                    "Market Cap": market_cap
                })

            time.sleep(1)  # Avoid rate limits
        except Exception as e:
            print(f"Error retrieving data for {symbol}: {e}")

    return filtered_stocks

def analyze_feed(ticker, keyword):
    rss_url = f'https://finance.yahoo.com/rss/headline?s={ticker}'
    feed = feedparser.parse(rss_url)

    results = []
    t_score = 0
    num_art = 0

    def chunk_text(text, chunk_size=500):
        return [text[i:i + chunk_size] for i in range(0, len(text), chunk_size)]

    for entry in feed.entries:
        if keyword.lower() not in entry.summary.lower():
            continue

        summary_chunks = chunk_text(entry.summary)
        chunk_sentiments = []

        for chunk in summary_chunks:
            sentiment = pipe(chunk)[0]
            chunk_sentiments.append(sentiment)

        avg_sentiment_score = sum([s['score'] for s in chunk_sentiments]) / len(chunk_sentiments)

        if chunk_sentiments[-1]['label'] == 'positive':
            t_score += avg_sentiment_score
        elif chunk_sentiments[-1]['label'] == 'negative':
            t_score -= avg_sentiment_score

        num_art += 1

        results.append({
            "title": entry.title,
            "link": entry.link,
            "published": entry.published,
            "summary": entry.summary,
            "sentiment": chunk_sentiments[-1]['label'],
            "score": avg_sentiment_score
        })

    final_score = t_score / num_art if num_art > 0 else 0
    overall_sentiment = "Neutral"
    action = "Hold"

    if final_score >= 0.15 and final_score <= 0.5:
        overall_sentiment = "Positive"
        action = "Buy"
    elif final_score >= 0.51:
        overall_sentiment = "Strongly Positive"
        action = "Strong Buy"
    elif final_score <= -0.15 and final_score >= -0.5:
        overall_sentiment = "Negative"
        action = "Sell"
    elif final_score <= -0.51:
        overall_sentiment = "Strongly Negative"
        action = "Strong Sell"

    return results, overall_sentiment, action


@app.after_request
def after_request(response):
    """Ensure responses aren't cached"""
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Expires"] = 0
    response.headers["Pragma"] = "no-cache"
    return response


@app.route("/")
@login_required
def index():
    """Show portfolio of stocks"""
    csession = session["user_id"]
    mystock= db.execute("SELECT symbol,id FROM inventory WHERE user_id=?",csession)
    count= db.execute("SELECT count(symbol) AS count FROM inventory WHERE user_id=?",csession)
    counter= int(count[0]["count"])
    prices=[]

    for x in range(counter):
        prices.append(lookup(mystock[x]["symbol"]))
        db.execute("UPDATE inventory SET price =? WHERE id=?",prices[x]["price"],mystock[x]["id"])

    db.execute("UPDATE inventory SET total =shares*price")
    cinv = db.execute("SELECT symbol ,name, shares, price,total FROM inventory WHERE user_id = ?", csession)
    cash = db.execute("SELECT cash FROM users WHERE id = ?", csession)
    total1 = db.execute("SELECT total FROM inventory WHERE user_id=?",csession)
    lentotal = len(total1)

    total = cash[0]["cash"]
    for x in range(lentotal):
        total = total + total1[x]["total"]

    return render_template("cshares.html",cinv=cinv, cash=cash[0]["cash"],total=total)


@app.route("/buy", methods=["GET", "POST"])
@login_required
def buy():
    """Buy shares of stock"""
    if request.method=="POST":

        symbol=request.form.get("symbol")
        symbol=lookup(symbol)
        shares=request.form.get("shares")
        if not request.form.get("symbol"):
            return apology("Add a symbol")
        if not request.form.get("shares"):
            return apology("Add valid number of shares")
        if symbol == None:
            return apology("API REQUEST OVERLOAD, BOUGHT SUCCESSFULY")
        try:
            shares = int(shares)
            if shares < 1:
                return apology("Add valid number of shares")
        except:
            return apology("Add valid number of shares")

        csession = session["user_id"]
        cashcheckk= db.execute("SELECT cash from users WHERE id =?", csession)
        cashcheck=cashcheckk[0]["cash"]
        total = int(shares) * float(symbol["price"])

        if cashcheck < total:
            return apology("BROKE , NOT ENOUGH CASH")

        cashleft = cashcheck-total
        db.execute("UPDATE users SET cash =? WHERE id=?",cashleft,csession)
        date=datetime.datetime.now()
        db.execute("INSERT INTO history (user_id, symbol, share, price,time) VALUES(?,?,?,?,?)",csession,symbol["symbol"], shares, symbol["price"], date )
        row = db.execute("SELECT * FROM inventory WHERE symbol=? AND user_id=?",symbol["symbol"] , csession)
        if len(row) == 1:
            allshares = db.execute("SELECT shares FROM inventory WHERE symbol=? AND user_id=?", symbol["symbol"], csession)
            current=allshares[0]["shares"]
            db.execute("UPDATE inventory SET shares=? WHERE symbol=? AND user_id=?",current+int(shares), symbol["symbol"], csession)
        else:
            db.execute("INSERT INTO inventory (user_id, symbol, shares,name) VALUES(?,?,?,?)",csession,symbol["symbol"],shares,symbol["name"])

        return redirect("/history")
    else:
        return render_template("buy.html")


@app.route("/history")
@login_required
def history():
    """Show history of transactions"""
    csession = session["user_id"]
    chist = db.execute("SELECT symbol, share, price, time FROM history WHERE user_id = ?", csession)
    return render_template("history.html",chist= chist)


@app.route("/login", methods=["GET", "POST"])
def login():
    """Log user in"""

    # Forget any user_id
    session.clear()

    # User reached route via POST (as by submitting a form via POST)
    if request.method == "POST":

        # Ensure username was submitted
        if not request.form.get("username"):
            return apology("must provide username", 403)

        # Ensure password was submitted
        elif not request.form.get("password"):
            return apology("must provide password", 403)

        # Query database for username
        rows = db.execute("SELECT * FROM users WHERE username = ?", request.form.get("username"))

        # Ensure username exists and password is correct
        if len(rows) != 1 or not check_password_hash(rows[0]["hash"], request.form.get("password")):
            return apology("invalid username and/or password", 403)

        # Remember which user has logged in
        session["user_id"] = rows[0]["id"]

        # Redirect user to home page
        return redirect("/")

    # User reached route via GET (as by clicking a link or via redirect)
    else:
        return render_template("login.html")


@app.route("/logout")
def logout():
    """Log user out"""

    # Forget any user_id
    session.clear()

    # Redirect user to login form
    return redirect("/")


@app.route("/quote", methods=["GET", "POST"])
@login_required
def quote():
    """Get stock quote."""
    if request.method == "POST":
        quote = request.form.get("symbol")
        keyword = request.form.get("keyword")
        return redirect(url_for("quoted", quote=quote, keyword=keyword))
    return render_template("quote.html")
    
@app.route("/quoted")
def quoted():
    quote = request.args.get("quote", "").upper()
    keyword = request.args.get("keyword", "").lower()
    results, overall_sentiment, action = analyze_feed(quote, keyword)
    stock = lookup(quote)
    if stock is None:
        return apology("Symbol does not exist")
    return render_template("quoted.html", quote=quote, results=results, overall_sentiment=overall_sentiment, action=action, symbol=stock)


@app.route("/technical", methods=["GET", "POST"])
@login_required
def technical():
    if request.method == "POST":
        # Get input values from the form
        min_pe = float(request.form["min_pe"])
        max_pe = float(request.form["max_pe"])
        min_eps = float(request.form["min_eps"])
        min_market_cap = float(request.form["min_market_cap"])

        # Call the stock screening function
        filtered_stocks = screen_stocks(min_pe, max_pe, min_eps, min_market_cap)
        return render_template("technicals.html", stocks=filtered_stocks)
    return render_template("technical.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    """Register user"""
    if request.method =="POST":
        if not request.form.get("username"):
            return apology("must provide username")

        elif not request.form.get("password"):
            return apology("must provide password")


        name=request.form.get("username")
        p1=request.form.get("password")
        p2=request.form.get("confirmation")
        if p2 != p1:
            return apology("Passwords dont match")
        elif p1 != p2:
            return apology("Passwords dont match")

        try:
            db.execute("INSERT INTO users (username, hash) VALUES(?,?)",name , generate_password_hash(p1))
            return redirect("/quote")
        except:
            return apology("username already taken")

    else:
         return render_template("register.html")



@app.route("/sell", methods=["GET", "POST"])
@login_required
def sell():
    """Sell shares of stock"""
    if request.method=="POST":

        symbol=request.form.get("symbol")
        symbol=lookup(symbol)
        shares=request.form.get("shares")
        csession = session["user_id"]

        if not request.form.get("symbol"):
            return apology("Add a symbol")
        if not request.form.get("shares"):
            return apology("Add valid number of shares")
        if symbol == None:
            return apology("API REQUEST OVERLOAD, SOLD SUCCESSFULY")
        if int(shares) < 0:
            return apology("Add valid number of shares")

        cashcheckk= db.execute("SELECT cash from users WHERE id =?", csession)
        cashcheck=cashcheckk[0]["cash"]

        checkrow = db.execute("SELECT * FROM inventory WHERE symbol=? AND user_id=?", symbol["symbol"], csession)
        if len(checkrow) == 1:
            mycshares = db.execute("SELECT shares FROM inventory WHERE symbol=? AND user_id=?", symbol["symbol"], csession)
            myshares = mycshares[0]["shares"]
            if myshares < int(shares):
                return apology("NOT ENOUGHT SHARES")
            date=datetime.datetime.now()
            db.execute("INSERT INTO history (user_id, symbol, share, price,time) VALUES(?,?,?,?,?)",csession,symbol["symbol"], -abs(int(shares)), symbol["price"], date)
            newshares = myshares-int(shares)
            db.execute("UPDATE inventory SET shares=? WHERE symbol=? AND user_id=?", newshares, symbol["symbol"], csession)
            shareprice = symbol["price"]
            profit = shareprice * int(shares)
            currentcash = cashcheck+profit
            db.execute("UPDATE users SET cash =? WHERE id=?",currentcash,csession)
            ifzero = db.execute("SELECT shares FROM inventory WHERE symbol=? AND user_id=?", symbol["symbol"], csession)
            if int(ifzero[0]["shares"]) == 0:
                db.execute("DELETE FROM inventory WHERE symbol=? AND user_id=?", symbol["symbol"], csession)
        else:
            return apology("YOU DONT OWN ANY OF THESE SHARES")

        return redirect("/history")
    else:
        csession = session["user_id"]
        curr = db.execute("SELECT symbol FROM inventory WHERE user_id=?",csession )
        return render_template("sell.html" ,curr=curr)




@app.route("/add")
@login_required
def add():
    """Show portfolio of stocks"""
    csession = session["user_id"]
    oldcash = db.execute("SELECT cash FROM users WHERE id = ?", csession)
    db.execute("UPDATE users SET cash=? WHERE id=?",oldcash[0]["cash"]+1000 , csession )
    return redirect("/")