# -*- coding: UTF-8 -*-
import os
import pandas as pd
import warnings
import json
import logging

# logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s')


def prepared_sand(ps_df, config):
    """
    Function to get the preprocess prepared sand data for plotting the distribution plot of top two higly influenced parameters

    Parameters
    -----------
    :param ps_df:prepared sand data 
    :type ps_df : pandas.DataFrame
    :param gen_config: General configuration file

    Returns
    -----------
    :return: process preared sand data
    :rtype: pandas.DataFrame

    """
    if not isinstance(ps_df, pd.DataFrame):
        raise TypeError("ps_df must be a pandas.DataFrame")
    if not isinstance(config, dict):
        raise TypeError("config must be a dictionary")

    ps_df = ps_df.fillna(method="ffill").fillna(method="bfill")
    ps_df = ps_df[["Date"]+list(config["optimum"].keys())]
    req_ps_df = ps_df[((ps_df["Date"] >= config["periods"]["monthwise"]["start_date"]) & (
        ps_df["Date"] <= config["periods"]["monthwise"]["end_date"]))]
    req_ps_df["Date"] = req_ps_df["Date"].dt.strftime("%b-%y")
    # logging.info('Read prepared sand data successfully')
    return req_ps_df
