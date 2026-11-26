"""
football_scraper - collects player statistics from Transfermarkt.

Pipeline:  league page -> list of clubs -> club stats page -> parsed players
           -> one CSV file per league and season.
"""

__version__ = "2.0.0"
