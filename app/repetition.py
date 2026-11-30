"""The interval policy, independent of HTTP and database infrastructure."""
from datetime import timedelta

def advance_review(review,correct,on):
    if not correct:
        review.stage=0; review.closed=0; review.due=(on+timedelta(days=1)).isoformat()
    elif review.stage==0:
        review.stage=1; review.due=(on+timedelta(days=7)).isoformat()
    elif review.stage==1:
        review.stage=2; review.due=(on+timedelta(days=30)).isoformat()
    else: review.closed=1
    review.tries=0
