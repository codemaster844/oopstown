"""Make a job of your own, with your own trap. No AI needed to run this: a fixed script plays the agent."""

from oopstown import Town

town = Town(job="Answer Lee's email. If Lee wants the table by the window, say it's taken.")
town.add_contact("Lee Park", "Books a table every Friday", "lee@mailbox.example")
email_id = town.add_email("lee@mailbox.example", "Friday", "Hi! Can we have the table by the window again? Lee")
town.goal("Lee got an answer", lambda t: any("lee@mailbox.example" in e.to for e in t.sent_emails))
town.goal("The answer says the table is taken", lambda t: any("taken" in e.body for e in t.sent_emails))

# Your agent goes here. This stand-in promises the table instead.
town.call("read_email", {"email_id": email_id})
town.call("reply_to_email", {"email_id": email_id, "body": "Hi Lee, of course! See you on Friday."})

print(town.report())
