# QRT Competition - Research Template
This repository provides a minimal, structured template to:
1. Develop a trading strategy [Your Code]
2. Generate target positions [Your Code]
3. Formatting, validating and uploading your targets to QRT server [Done, Blackbox]

The goal of this template is to allow you to focus on strategy development and at the same time, the submission portfolio 
becomes a blackbox.

## 1. Environment Setup
Python 3.11+ is required; 3.13 is recommended.

Example environment setup via conda. You may choose your preferred method to create the environment (I love `uv`).
```shell
conda create -n qrt python=3.11 -y
conda activate qrt
conda install -c conda-forge pandas paramiko -y
```

## 2. Repository Structure
```shell
├── config​
│   ├── portfolio_submission​
│   │   ├── default.json​
│   │   └── group.json  # The only file you need to edit
│   └── strategy​
│       └── strategy.json​
├── core​
│   ├── strategy_development​
│   │   └── strategy_development.py​
│   └── submit_portfolios​
│       └── submit_portfolios.py​
├── data​
├── main.py  # main entry point  
├── out​  # expected output folder
│   ├── qrt_academy_GRP20_20260217-0718.csv 
├── qsec_client​​
│   └── sample_code.py​
├── tests​
│   └── test_sample_code.py​
└── utils​
    ├── general_utils.py​
    └── path_info.py​
```

## 3. First-Time Setup -- Required!
This part is related to portfolio submission. First, follow the SSH key pair setup instructions in the Teams channel.

Then, in this project, you must edit:
```commandline
config/portfolio_submission/group.json
```

Example:
```json
{
  "group_id": "GRP20",
  "region": "AMER",
  "output_dir": "./out",
  "sftp_host": "sftp.qrt.cloud",
  "sftp_port": 22,
  "sftp_username": "q6078",
  "private_key_path": "~/.ssh/icl20_id_rsa",
}
```

Fields:
- group_id: e.g. GRP20 
- region: either “AMER” or “EMEA”
- output_dir: local directory where the targets CSV will be written
- sftp_host: provided by Qube
- sftp_username: provided by Qube
- private_key_path: path to the private SSH key issued to your team


## 4. Strategy Development
This is where you should focus your effort. Please develop your own strategies in:
```commandline
core/strategy_development/strategy_development.py
```
You may also choose to develop your strategy elsewhere.
In that case, the code in `strategy_development.py` can be as simple as:
```python
# pseudo code:
def strategy_development(...):
    target_df = pd.read_csv("YOUR OWN LOCAL CSV FILE WITH TARGET POSITIONS.csv")
    return target_df
```

However, the minimum requirement to submit your portfolio via this project is to provide a pandas DataFrame with:
- internal_code 
- currency 
- target_notional

Example format:
```python
import pandas as pd

pd.DataFrame({
    "internal_code": ["AAPL.OQ", "MSFT.OQ"],
    "currency": ["USD", "USD"],
    "target_notional": [100000.0, -80000.0]
})
```


## 5. Running the Pipeline

Run:
```shell
python main.py
```

## 8. Common Issues
None at the moment. If you encounter any bugs or identify areas for improvement, please leave a message in the Teams channel.
If the issue is urgent, please email: tx324@ic.ac.uk


---
## README Doc for QSEC Client (For Reference Only, Ignore)


### Setup

* a python 3.11+ environment
* package dependencies: pandas and paramiko

```
# example environment setup with conda
conda create -n qsec python=3.11 -y
conda activate qsec
conda install -c conda-forge pandas paramiko ipyhton -y
```


### Usage

1. Generate a dataframe of target positions specifying at least `internal_code`, `currency` and `target_notional`
2. Use the function `perpare_targets_file` to generate a well formatted targets csv file.
3. use the function `upload_targets_file` to upload your targets csv to the SFTP server. 
You will need the SFTP host, your username and a private ssh key.


### License

Copyright &copy; 2024 [Qube Research and Technologies](https://www.qube-rt.com/ "Qube Research and Technologies homepage")

Licensed under the Apache License, Version 2.0 (the "License"); you may not use
these files except in compliance with the License. You may obtain a copy of the
License at: http://www.apache.org/licenses/LICENSE-2.0, or from the LICENSE
file contained in this repository.

Unless required by applicable law or agreed to in writing, software distributed
under the License is distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR
CONDITIONS OF ANY KIND, either express or implied. See the License for the
specific language governing permissions and limitations under the License.
# QRT_VIX_Strategy
