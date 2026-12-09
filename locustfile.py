from locust import HttpUser, between, task


class SoccerFan(HttpUser):
    wait_time = between(0.2, 1)

    @task
    def browse(self):
        self.client.get("/matches")

    @task
    def view_season(self):
        self.client.get("/seasons/2026/statistics", name="/seasons/{season}/statistics")
