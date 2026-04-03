from core.strategy_development.strategy_development import strategy_development
from core.submit_portfolios.submit_portfolios import submit_portfolios
from utils.general_utils import load_portfolio_submission_cfg, load_strategy_cfg


def main(is_update=False):
    portfolio_submission_cfg = load_portfolio_submission_cfg()
    strategy_cfg = load_strategy_cfg()

    targets = strategy_development(strategy_cfg)

    submit_portfolios(portfolio_submission_cfg, targets, is_update)
    return


if __name__ == '__main__':
    main(is_update=True)
