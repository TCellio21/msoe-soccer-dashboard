DECLARE test_year INT64 DEFAULT (SELECT MAX(season) FROM soccer_data.matches);
DECLARE p FLOAT64 DEFAULT (SELECT AVG(win) FROM soccer_data.matches WHERE season < test_year);
WITH metrics AS (
  SELECT accuracy, log_loss FROM ML.EVALUATE(MODEL soccer_model.win,
    (SELECT venue,recent_win,recent_gf,recent_ga,win FROM soccer_data.matches WHERE season=test_year))
), baseline AS (
  SELECT COUNT(*) AS sample_size, AVG(IF(win=IF(p>=0.5,1,0),1,0)) AS baseline_accuracy,
    -AVG(IF(win=1,LN(p),LN(1-p))) AS baseline_log_loss
  FROM soccer_data.matches WHERE season=test_year
)
SELECT test_year, p AS training_win_rate, metrics.*, baseline.* FROM metrics CROSS JOIN baseline;
