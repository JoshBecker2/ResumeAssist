## ResumeAssist: Group 3 Final Project README

### Install Dependencies:
1. Create venv: `python -m venv .venv` + activate

2. Download requirements: `pip install -r requirements.txt`

3. Ensure ollama is running on PC: `ollama serve` from terminal

4. Pull model `llava-phi3` - was llama3.2:1b

### Running the App:

From the main project directory, with the `venv` activated, run `python app.py` and ensure port 5000 is open. 

To use a different model update the `_MODEL` variable in `app.py`