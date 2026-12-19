# Code Review Sample

Review material for the Code Analysis Agent: one small module with two
functions. The listing below is the only source material for a review
request — findings must cite these line numbers.

## Module under review

 1  def append_item(item, bucket=[]):
 2      bucket.append(item)
 3      return bucket
 4
 5  def fetch_rates(base):
 6      resp = requests.get(f"https://api.example.com/rates?base={base}")
 7      return resp.json()["rates"]

## Review checklist

- Correctness of each function's contract and return value
- Robustness of external calls (timeouts, status handling)
- Safety of default arguments and payload access
- Security of URL construction
